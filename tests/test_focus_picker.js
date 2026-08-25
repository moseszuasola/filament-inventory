const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Go to Cost tab
    await page.click('[data-tab="cost"]');
    await page.waitForTimeout(500);

    // Add material row
    await page.click('#cost-add-material-btn');
    await page.waitForTimeout(200);

    // Click "Choose Spool" to open picker
    await page.click('button:has-text("Choose Spool")');
    await page.waitForTimeout(400);

    // Check picker modal is visible with results
    const pickerVisible = await page.isVisible('#spool-picker-modal');
    console.log('Picker modal visible:', pickerVisible ? '✅' : '❌');
    const cardCount = await page.locator('#picker-results .picker-card').count();
    console.log('Picker cards:', cardCount);

    // Click first card to select a spool
    await page.click('#picker-results .picker-card:first-child');
    await page.waitForTimeout(300);

    // Check spool label updated
    const labelText = await page.textContent('[id^="cost-spool-label-"]');
    console.log('Selected spool label:', labelText);

    // Now type grams — check focus is preserved across multiple characters
    const gramsInput = await page.$('[id^="cost-row-grams-"]');
    await gramsInput.focus();
    await page.keyboard.type('123');
    await page.waitForTimeout(200);
    const gramsValue = await gramsInput.inputValue();
    console.log('Grams after typing 123:', gramsValue, gramsValue === '123' ? '✅' : '❌');

    // Type hours
    const hoursInput = await page.$('[id^="cost-row-hours-"]');
    await hoursInput.focus();
    await page.keyboard.type('45');
    await page.waitForTimeout(200);
    const hoursValue = await hoursInput.inputValue();
    console.log('Hours after typing 45:', hoursValue, hoursValue === '45' ? '✅' : '❌');

    // Check totals computed
    const rawTotal = await page.textContent('#cost-raw-total');
    console.log('Raw total:', rawTotal);

    // Add extra material
    await page.click('#cost-add-extra-btn');
    await page.waitForTimeout(200);
    const extraDesc = await page.$('[id^="cost-extra-desc-"]');
    const extraCost = await page.$('[id^="cost-extra-cost-"]');
    await extraDesc.fill('Keychain');
    await extraCost.fill('30');
    await page.waitForTimeout(200);

    const extrasTotal = await page.textContent('#cost-extras-total');
    console.log('Extras total:', extrasTotal);

    // Save product
    await page.fill('#cost-product-name', 'Focus Test Product');
    const [saveRes] = await Promise.all([
        page.waitForResponse(resp => resp.url().includes('/api/products') && resp.status() === 200),
        page.click('#cost-save-product-btn'),
    ]);
    const saveJson = await saveRes.json();
    console.log('Saved:', JSON.stringify(saveJson));

    // Verify in products tab
    await page.click('[data-tab="products"]');
    await page.waitForTimeout(500);
    const prodText = await page.$eval('.inventory-table tbody tr', tr => tr.innerText.replace(/\n/g, ' | '));
    console.log('Product row:', prodText.slice(0, 150));

    // Clean up
    await fetch(`http://127.0.0.1:5001/api/products/${saveJson.product_id}`, { method: 'DELETE' });

    await browser.close();
})();
