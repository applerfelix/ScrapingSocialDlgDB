import asyncio
import csv
import logging
import nest_asyncio
from playwright.async_api import async_playwright
import tkinter as tk
from tkinter import simpledialog


# Enable nested event loop support
nest_asyncio.apply()

# Configure logging
logging.basicConfig(filename='scraper.log', level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')

def get_url_from_popup():
    root = tk.Tk()
    root.withdraw()  # Hide the main tkinter window
    default_url = 'https://employment-social-affairs.ec.europa.eu/policies-and-activities/eu-employment-policies/social-dialogue/social-dialogue-texts-database_en'
    url = simpledialog.askstring("Input", "Please enter the Database URL:", initialvalue=default_url)
    root.destroy()
    return url if url else default_url

def get_outputfile_from_popup():
    root = tk.Tk()
    root.withdraw()
    default_file = 'social_dialogue_metadata.csv'
    outfile = simpledialog.askstring("Input", "Please enter the output file name:", initialvalue=default_file)
    root.destroy()
    return outfile if outfile else default_file


# Main database page URL
MAIN_PAGE_URL = get_url_from_popup()
# Output CSV file
OUTPUT_FILE = get_outputfile_from_popup()

async def scrape():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        logging.info("Navigating to the database page.")
        await page.goto(MAIN_PAGE_URL)

        try:
            # Wait for iframe and get its frame
            iframe_element = await page.wait_for_selector('iframe')
            frame = await iframe_element.content_frame()

            if not frame:
                logging.error("Iframe not found.")
                await browser.close()
                return

            logging.info("Clicking the Search button inside the iframe.")
            await frame.wait_for_selector('input#search', timeout=10000)
            await frame.click('input#search')
            await frame.wait_for_selector('table.dataTable', timeout=10000)
            logging.info("Search button clicked and results loaded.")

            # Collect all record links across pages
            record_links = []
            while True:
                links = await frame.query_selector_all('table.dataTable a')
                for link in links:
                    href = await link.get_attribute('href')
                    if href and 'agreementId=' in href:
                        full_url = f"https://ec.europa.eu/social/{href}"
                        record_links.append(full_url)

                # Check for next page button
                next_button = await frame.query_selector('a.paginate_button.next:not(.disabled)')
                if next_button:
                    await next_button.click()
                    await frame.wait_for_timeout(2000)
                else:
                    break

            logging.info(f"Found {len(record_links)} record URLs.")

            # Visit each record page and extract metadata
            results = []
            for idx, url in enumerate(record_links):
                logging.info(f"Scraping record {idx + 1}/{len(record_links)}: {url}")
                try:
                    record_page = await context.new_page()
                    await record_page.goto(url)
                    await record_page.wait_for_selector('table#dswDT', timeout=10000)
                    rows = await record_page.query_selector_all('table#dswDT tr')

                    record_data = {}
                    for row in rows:
                        cells = await row.query_selector_all('td')
                        if len(cells) == 2:
                            key = await cells[0].inner_text()
                            value = await cells[1].inner_text()
                            record_data[key.strip()] = value.strip()

                    results.append(record_data)
                    await record_page.close()
                except Exception as e:
                    logging.error(f"Error scraping {url}: {e}")

            # Save to CSV
            if results:
                keys = sorted(set(k for r in results for k in r.keys()))
                with open(OUTPUT_FILE, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=keys)
                    writer.writeheader()
                    writer.writerows(results)

                logging.info(f"Saved {len(results)} records to {OUTPUT_FILE}.")
            else:
                logging.warning("No records scraped.")

        except Exception as e:
            logging.error(f"Error submitting search form: {e}")

        await browser.close()

# Run the scraper
asyncio.run(scrape())

