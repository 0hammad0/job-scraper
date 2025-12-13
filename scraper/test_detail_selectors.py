"""Test script to find working description selectors on Dice job detail pages."""
import asyncio
from playwright.async_api import async_playwright


async def test_detail_page():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=['--disable-blink-features=AutomationControlled']
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()

        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            window.chrome = { runtime: {} };
        """)

        # First get a job ID from search
        search_url = "https://www.dice.com/jobs?q=python&page=1"
        print(f"Loading search: {search_url}")
        await page.goto(search_url, wait_until='domcontentloaded', timeout=60000)
        await asyncio.sleep(5)

        # Get first job ID
        job_id = await page.evaluate('''() => {
            const link = document.querySelector('a[href*="/job-detail/"]');
            if (!link) return null;
            const href = link.getAttribute('href');
            const match = href.match(/job-detail\\/([a-f0-9-]+)/i);
            return match ? match[1] : null;
        }''')

        if not job_id:
            print("No job found!")
            await browser.close()
            return

        print(f"Found job ID: {job_id}")

        # Navigate to detail page
        detail_url = f"https://www.dice.com/job-detail/{job_id}"
        print(f"\nLoading detail: {detail_url}")
        await page.goto(detail_url, wait_until='domcontentloaded', timeout=60000)
        await asyncio.sleep(5)

        # Test various selectors
        selectors_to_test = [
            "[data-testid='jobDescriptionHtml']",
            "#jobDescriptionHtml",
            "[data-cy='job-description']",
            ".job-description",
            "[class*='jobDescription']",
            "#job-description",
            "div[class*='description']",
            "[data-testid='descriptionContainer']",
            "[class*='Description']",
            "article",
            "main",
            "[role='main']",
            ".prose",
            "[class*='content']"
        ]

        print("\n=== Testing Description Selectors ===")
        for selector in selectors_to_test:
            try:
                element = await page.query_selector(selector)
                if element:
                    text = await element.inner_text()
                    text_preview = text[:200].replace('\n', ' ') if text else 'EMPTY'
                    print(f"\n[FOUND] {selector}")
                    print(f"  Text length: {len(text) if text else 0}")
                    print(f"  Preview: {text_preview}...")
                else:
                    print(f"[NOT FOUND] {selector}")
            except Exception as e:
                print(f"[ERROR] {selector}: {e}")

        # Also check the full page structure
        print("\n\n=== Analyzing Page Structure ===")
        structure = await page.evaluate('''() => {
            const result = {
                allIds: [],
                allTestIds: [],
                allDataCy: [],
                mainContent: null
            };

            // Find all elements with id containing 'desc' or 'job'
            document.querySelectorAll('[id]').forEach(el => {
                if (el.id.toLowerCase().includes('desc') ||
                    el.id.toLowerCase().includes('job') ||
                    el.id.toLowerCase().includes('content')) {
                    result.allIds.push({
                        id: el.id,
                        tag: el.tagName,
                        textLength: el.innerText?.length || 0
                    });
                }
            });

            // Find all data-testid
            document.querySelectorAll('[data-testid]').forEach(el => {
                result.allTestIds.push({
                    testId: el.getAttribute('data-testid'),
                    tag: el.tagName,
                    textLength: el.innerText?.length || 0
                });
            });

            // Find all data-cy
            document.querySelectorAll('[data-cy]').forEach(el => {
                result.allDataCy.push({
                    cy: el.getAttribute('data-cy'),
                    tag: el.tagName,
                    textLength: el.innerText?.length || 0
                });
            });

            // Find main content area
            const main = document.querySelector('main') || document.querySelector('[role="main"]');
            if (main) {
                result.mainContent = {
                    tag: main.tagName,
                    className: main.className?.substring(0, 100),
                    textLength: main.innerText?.length || 0
                };
            }

            return result;
        }''')

        print("\nElements with relevant IDs:")
        for item in structure.get('allIds', []):
            print(f"  #{item['id']} ({item['tag']}) - {item['textLength']} chars")

        print("\nAll data-testid attributes:")
        for item in structure.get('allTestIds', []):
            print(f"  [data-testid='{item['testId']}'] ({item['tag']}) - {item['textLength']} chars")

        print("\nAll data-cy attributes:")
        for item in structure.get('allDataCy', []):
            print(f"  [data-cy='{item['cy']}'] ({item['tag']}) - {item['textLength']} chars")

        if structure.get('mainContent'):
            print(f"\nMain content: {structure['mainContent']}")

        # Save screenshot
        await page.screenshot(path="debug_detail_page.png", full_page=False)
        print("\nScreenshot saved to debug_detail_page.png")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(test_detail_page())
