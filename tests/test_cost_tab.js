const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Navigate to Cost tab
    await page.click('[data-tab="cost"]');
    await page.waitForTimeout(500);

    // Check spool select populated
    const options = await page.$$eval('#cost-spool-select option', opts => opts.map(o => o.textContent));
    console.log('Spool options count:', options.length);
    console.log('First few:', options.slice(0, 4));

    // Select first spool
    await page.selectOption('#cost-spool-select', { index: 1 });

    // Fill values
    await page.fill('#cost-grams', '50');
    await page.fill('#cost-hours', '3');
    await page.fill('#cost-markup', '20');
    await page.fill('#cost-kwh-rate', '15');

    // Calculate
    await page.click('#cost-calculate-btn');
    await page.waitForTimeout(300);

    const result = await page.$eval('#cost-result', el => el.innerText);
    console.log('Cost result text:', result.replace(/\n/g, ' | '));

    await browser.close();
})();
