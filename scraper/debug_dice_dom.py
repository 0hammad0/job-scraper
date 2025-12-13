"""
Debug script to inspect Dice.com DOM structure and find the right selectors.
"""
import asyncio
from playwright.async_api import async_playwright


async def inspect_dice_dom():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)  # Non-headless to see
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            viewport={'width': 1920, 'height': 1080}
        )
        page = await context.new_page()

        # Navigate to Dice.com search
        url = "https://www.dice.com/jobs?q=python&page=1"
        print(f"Loading: {url}")
        await page.goto(url, wait_until='domcontentloaded')

        # Wait for content to load
        await asyncio.sleep(5)

        # Analyze the DOM structure
        dom_analysis = await page.evaluate('''() => {
            const analysis = {
                jobLinks: [],
                allClasses: new Set(),
                sampleCards: [],
                companyElements: [],
                locationElements: [],
                salaryElements: []
            };

            // Find all job-detail links
            const jobLinks = document.querySelectorAll('a[href*="/job-detail/"]');
            analysis.jobLinksCount = jobLinks.length;

            // Analyze first 3 job links in detail
            for (let i = 0; i < Math.min(3, jobLinks.length); i++) {
                const link = jobLinks[i];
                const href = link.getAttribute('href');

                // Find parent card
                let card = link.closest('dhi-search-card') ||
                           link.closest('[data-cy="search-card"]') ||
                           link.closest('[class*="card"]') ||
                           link.closest('article') ||
                           link.parentElement?.parentElement?.parentElement?.parentElement;

                if (!card) {
                    // Try going up the DOM tree
                    let parent = link.parentElement;
                    for (let j = 0; j < 10 && parent; j++) {
                        if (parent.tagName === 'DHI-SEARCH-CARD' ||
                            parent.className?.includes('card') ||
                            parent.className?.includes('Card') ||
                            parent.className?.includes('search-result')) {
                            card = parent;
                            break;
                        }
                        parent = parent.parentElement;
                    }
                }

                const cardInfo = {
                    href: href,
                    linkText: link.textContent?.trim().substring(0, 100),
                    linkInnerHTML: link.innerHTML.substring(0, 200),
                    cardTagName: card?.tagName,
                    cardClassName: card?.className?.substring(0, 200),
                    cardInnerText: card?.innerText?.substring(0, 500),
                    cardChildren: []
                };

                // Analyze card children
                if (card) {
                    const allElements = card.querySelectorAll('*');
                    for (const el of allElements) {
                        if (el.className) {
                            const classes = el.className.toString().split(' ');
                            classes.forEach(c => {
                                if (c && c.length > 2) {
                                    analysis.allClasses.add(c);
                                }
                            });
                        }
                    }

                    // Look for specific patterns
                    const elementsToCheck = [
                        'a[data-cy="card-company-link"]',
                        '[data-cy="card-company"]',
                        '[data-cy*="company"]',
                        '[class*="company"]',
                        '[class*="Company"]',
                        'a[href*="/company/"]',
                        '[data-cy="card-location"]',
                        '[data-cy*="location"]',
                        '[class*="location"]',
                        '[class*="Location"]',
                        '[data-cy="card-salary"]',
                        '[data-cy*="salary"]',
                        '[class*="salary"]',
                        '[class*="Salary"]',
                        '[class*="compensation"]',
                        '[data-cy="posted-date"]',
                        '[data-cy*="posted"]',
                        '[class*="posted"]',
                        'span[title]',
                        'span[data-testid]',
                        '[data-testid]'
                    ];

                    for (const selector of elementsToCheck) {
                        const found = card.querySelectorAll(selector);
                        if (found.length > 0) {
                            cardInfo.cardChildren.push({
                                selector: selector,
                                count: found.length,
                                texts: Array.from(found).slice(0, 3).map(f => ({
                                    text: f.textContent?.trim().substring(0, 100),
                                    tagName: f.tagName,
                                    className: f.className?.substring?.(0, 100) || ''
                                }))
                            });
                        }
                    }
                }

                analysis.sampleCards.push(cardInfo);
            }

            // Convert Set to Array for JSON
            analysis.allClasses = Array.from(analysis.allClasses).slice(0, 100);

            return analysis;
        }''')

        print("\n=== DOM Analysis ===")
        print(f"Total job links found: {dom_analysis.get('jobLinksCount', 0)}")

        print("\n=== Sample Cards ===")
        for i, card in enumerate(dom_analysis.get('sampleCards', [])):
            print(f"\n--- Card {i+1} ---")
            print(f"Href: {card.get('href')}")
            print(f"Link text: {card.get('linkText')}")
            print(f"Card tag: {card.get('cardTagName')}")
            print(f"Card class: {card.get('cardClassName')}")
            print(f"Card text preview: {card.get('cardInnerText', '')[:300]}...")

            print("\nFound elements:")
            for child in card.get('cardChildren', []):
                print(f"  {child['selector']}: {child['count']} found")
                for text_info in child.get('texts', []):
                    print(f"    - [{text_info['tagName']}] {text_info['text']}")

        print("\n=== All Classes Found (first 50) ===")
        for cls in dom_analysis.get('allClasses', [])[:50]:
            print(f"  {cls}")

        # Save screenshot
        await page.screenshot(path="debug_dice_search.png", full_page=False)
        print("\nScreenshot saved to debug_dice_search.png")

        # Save HTML
        html = await page.content()
        with open("debug_dice_search.html", "w", encoding="utf-8") as f:
            f.write(html)
        print("HTML saved to debug_dice_search.html")

        # Keep browser open for manual inspection
        input("\nPress Enter to close browser...")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(inspect_dice_dom())
