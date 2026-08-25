const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // 1. Go to Catalogs, select Polymaker
    await page.click('[data-tab="catalogs"]');
    await page.waitForTimeout(500);
    await page.selectOption('#catalog-brand-select', 'Polymaker');
    await page.waitForTimeout(800);

    // 2. Click "Add to Inventory" on first card
    await page.click('.catalog-card:first-child button:has-text("Add to Inventory")');
    await page.waitForTimeout(400);

    // 3. Fill in purchase price
    await page.fill('[name="purchase_price"]', '1200');
    await page.waitForTimeout(100);

    // 4. Fill in qty
    await page.fill('[name="quantity"]', '2');

    // 5. Save
    await page.click('#spool-form-submit-btn');
    await page.waitForTimeout(800);

    // Close success modal first (it may be on top)
    const successModalClose = await page.$('#add-success-modal .close');
    if (successModalClose) {
        await successModalClose.click();
        await page.waitForTimeout(200);
    }

    // Close add inventory modal
    const invModalClose = await page.$('#add-inventory-modal .close');
    if (invModalClose) {
        await invModalClose.click();
        await page.waitForTimeout(200);
    }

    // 6. Check inventory for the new spool with price
    await page.click('[data-tab="inventory"]');
    await page.waitForTimeout(600);

    // Check if any spool has ₱1.2000/g (1200 / 1000g = 1.2)
    const text = await page.textContent('#inventory-list');
    const hasPrice = text.includes('₱1.2000') || text.includes('1.2000');
    console.log('New catalog item has price:', hasPrice ? '✅' : '❌');

    // Get the spool ID from the first row to clean up
    const firstRow = await page.$eval('.inventory-table tbody tr', tr => tr.innerText.split('\t')[0].trim());
    console.log('Created spool ID:', firstRow);

    // Clean up: delete the test spool
    if (firstRow) {
        await fetch(`http://127.0.0.1:5001/api/spools/${firstRow}`, { method: 'DELETE' });
    }

    await browser.close();
})();
