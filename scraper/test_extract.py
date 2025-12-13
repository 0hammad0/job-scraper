"""Test the actual extraction logic"""
import asyncio
from playwright.async_api import async_playwright


async def test_extraction():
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

        url = "https://www.dice.com/jobs?q=python&page=1"
        print(f"Loading: {url}")

        await page.goto(url, wait_until='domcontentloaded', timeout=60000)
        print("Waiting 8 seconds for React to render...")
        await asyncio.sleep(8)

        # Run the extraction logic
        result = await page.evaluate('''() => {
            const jobs = [];
            const debugInfo = [];

            // Helper functions
            function isLikelyLocation(text) {
                if (!text) return false;
                const patterns = [
                    /\\b(remote|hybrid|on-?site)\\b/i,
                    /\\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\\b/,
                    /\\b(Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming)\\b/i,
                    /\\b(District of Columbia|DC)\\b/i,
                    /\\b\\d{5}\\b/,
                    /\\bin\\s+[A-Z][a-z]+/
                ];
                return patterns.some(p => p.test(text));
            }

            function isLikelyPostedDate(text) {
                if (!text) return false;
                const patterns = [
                    /^today$/i,
                    /^\\d+\\s*(d|day|days|h|hour|hours|w|week|weeks|m|month|months)\\s*ago$/i,
                    /^posted\\s/i,
                    /^just\\s+now$/i,
                    /^yesterday$/i
                ];
                return patterns.some(p => p.test(text.trim()));
            }

            function isLikelySalary(text) {
                if (!text) return false;
                return /(\\$[\\d,]+|\\d+k|\\d+K|\\/hr|\\/hour|\\/year|\\/yr|per hour|per year|salary)/i.test(text);
            }

            function isLikelyEmploymentType(text) {
                if (!text) return false;
                return /\\b(full[-\\s]?time|part[-\\s]?time|contract|contractor|c2c|w2|1099|temp|temporary|permanent|freelance)\\b/i.test(text);
            }

            const jobLinks = document.querySelectorAll('a[href*="/job-detail/"]');
            debugInfo.push('Found ' + jobLinks.length + ' job links total');

            const processedIds = new Set();

            for (const link of jobLinks) {
                const href = link.getAttribute('href') || '';
                const match = href.match(/job-detail\\/([a-f0-9-]+)/i);
                if (!match) continue;

                const jobId = match[1];
                let title = link.textContent?.trim() || '';

                // Skip non-title links BEFORE marking as processed
                if (!title || title.length < 3 ||
                    title.toLowerCase() === 'apply now' ||
                    title.toLowerCase() === 'apply' ||
                    title.toLowerCase() === 'easy apply' ||
                    title.toLowerCase().includes('view details')) {
                    continue;
                }

                // NOW check if already processed
                if (processedIds.has(jobId)) continue;
                processedIds.add(jobId);

                // Find parent card
                let card = link.parentElement;
                for (let i = 0; i < 10 && card; i++) {
                    if (card.className && (
                        card.className.includes('rounded-lg') ||
                        card.className.includes('shadow') ||
                        card.className.includes('border') ||
                        card.className.includes('card')
                    )) {
                        if (card.innerText && card.innerText.length > 100) break;
                    }
                    card = card.parentElement;
                }

                if (!card) {
                    card = link.parentElement?.parentElement?.parentElement?.parentElement;
                }

                let company = '';
                let location = '';
                let salary = '';
                let postedDate = '';
                let employmentType = '';

                if (card) {
                    const lines = (card.innerText || '').split('\\n')
                        .map(l => l.trim())
                        .filter(l => l && l.length > 0);

                    for (const line of lines) {
                        if (line === title) continue;
                        if (line === 'Apply Now' || line === 'Apply' || line === 'Save' ||
                            line === 'Easy Apply') continue;

                        if (!salary && line.length < 100 && isLikelySalary(line)) { salary = line; continue; }
                        if (!postedDate && isLikelyPostedDate(line)) { postedDate = line; continue; }
                        if (!location && isLikelyLocation(line)) { location = line; continue; }
                        if (!employmentType && isLikelyEmploymentType(line)) { employmentType = line; continue; }
                        if (!company && line.length > 2 && line.length < 100 &&
                            !line.includes('About the') && !line.includes('...')) {
                            company = line;
                        }
                    }
                }

                jobs.push({
                    id: jobId.substring(0, 8),
                    title: title,
                    company: company || 'Unknown',
                    location: location || null,
                    salary: salary || null,
                    posted: postedDate || null,
                    type: employmentType || null
                });
            }

            return { jobs, debugInfo };
        }''')

        print(f"\n=== Extraction Results ===")
        for info in result.get('debugInfo', []):
            print(f"DEBUG: {info}")

        jobs = result.get('jobs', [])
        print(f"\nExtracted {len(jobs)} jobs:")
        for job in jobs[:10]:  # First 10
            print(f"  [{job['id']}] {job['title']}")
            print(f"      Company: {job['company']}, Location: {job['location']}")
            print(f"      Posted: {job['posted']}, Type: {job['type']}, Salary: {job['salary']}")

        await browser.close()


if __name__ == "__main__":
    asyncio.run(test_extraction())
