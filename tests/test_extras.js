const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Go to Cost tab
    await page.click('[data-tab="cost"]');
    await page.waitForTimeout(500);

    // Add material
    await page.click('#cost-add-material-btn');
    await page.waitForTimeout(200);
    const spoolSelect = await page.$('.cost-row-spool');
    const firstOption = await spoolSelect.$eval('option:nth-child(2)', o => o.value);
    await spoolSelect.selectOption({ value: firstOption });
    await page.waitForTimeout(100);
    await page.fill('.cost-row-grams', '50');
    await page.fill('.cost-row-hours', '3');
    await page.waitForTimeout(300);

    // Add extra material (keychain)
    await page.click('#cost-add-extra-btn');
    await page.waitForTimeout(200);
    const extraDesc = await page.$('.cost-extra-desc');
    const extraCost = await page.$('.cost-extra-cost');
    await extraDesc.fill('Metal Keychain');
    await extraCost.fill('25');
    await page.waitForTimeout(300);

    // Check totals include extras
    const extrasTotal = await page.textContent('#cost-extras-total');
    console.log('Extras total:', extrasTotal);

    // Save product
    await page.fill('#cost-product-name', 'Keychain Print Test');
    const [saveRes] = await Promise.all([
        page.waitForResponse(resp => resp.url().includes('/api/products') && resp.status() === 200),
        page.click('#cost-save-product-btn'),
    ]);
    const saveJson = await saveRes.json();
    console.log('Product saved:', JSON.stringify(saveJson));

    await page.waitForTimeout(600);

    // View product in Products tab
    await page.click('[data-tab="products"]');
    await page.waitForTimeout(500);
    const viewBtn = await page.$('#products-list .inventory-table tbody tr:first-child button:has-text("View")');
    if (viewBtn) {
        await viewBtn.click();
        await page.waitForTimeout(400);
        const printBody = await page.textContent('#invoice-print-body');
        const hasExtra = printBody.includes('Metal Keychain') && printBody.includes('₱25');
        console.log('View modal has extras:', hasExtra ? '✅ Yes' : '❌ No');
    }

    await browser.close();
})();
