const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Navigate to Catalogs
    await page.click('[data-tab="catalogs"]');
    await page.waitForTimeout(600);

    // Check brand select populated
    const brandOptions = await page.$$eval('#catalog-brand-select option', opts => opts.map(o => o.textContent));
    console.log('Brand options:', brandOptions.slice(0, 4));
    console.log('Has catalogs:', brandOptions.length > 1 ? '✅' : '❌');

    // Select Polymaker
    await page.selectOption('#catalog-brand-select', 'Polymaker');
    await page.waitForTimeout(800);

    const status = await page.textContent('#catalog-status');
    console.log('Status:', status);

    const cardCount = await page.locator('#catalog-results-grid .catalog-card').count();
    console.log('Cards loaded:', cardCount > 0 ? `✅ (${cardCount})` : '❌');

    // Test search
    await page.fill('#catalog-search-input', 'Black');
    await page.waitForTimeout(600);
    const searchCount = await page.locator('#catalog-results-grid .catalog-card').count();
    console.log('After "Black" search:', searchCount > 0 && searchCount < cardCount ? `✅ (${searchCount})` : '❌');

    // Click Add to Inventory on first card
    const [modalVisible] = await Promise.all([
        page.waitForSelector('#add-inventory-modal:not(.hidden)', { timeout: 3000 }).then(() => true).catch(() => false),
        page.click('.catalog-card:first-child button:has-text("Add to Inventory")'),
    ]);
    await page.waitForTimeout(400);
    console.log('Add inventory modal opened:', modalVisible ? '✅' : '❌');

    const brandVal = await page.$eval('[name="brand"]', el => el.value);
    const colorVal = await page.$eval('[name="color_name"]', el => el.value);
    console.log('Brand pre-filled:', brandVal ? '✅ ' + brandVal : '❌');
    console.log('Color pre-filled:', colorVal ? '✅ ' + colorVal : '❌');

    // Cancel
    await page.click('#add-inventory-modal .close');
    await page.waitForTimeout(200);

    await browser.close();
})();
