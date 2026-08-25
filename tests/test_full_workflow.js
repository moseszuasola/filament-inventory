const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // 1. Cost tab: add material, save product
    await page.click('[data-tab="cost"]');
    await page.waitForTimeout(500);

    await page.click('#cost-add-material-btn');
    await page.waitForTimeout(200);

    // Select first spool from dropdown
    const spoolSelect = await page.$('.cost-row-spool');
    const firstOption = await spoolSelect.$eval('option:nth-child(2)', o => o.value);
    await spoolSelect.selectOption({ value: firstOption });
    await page.waitForTimeout(100);

    await page.fill('.cost-row-grams', '50');
    await page.fill('.cost-row-hours', '3');
    await page.waitForTimeout(300);

    // Fill product name and save
    await page.fill('#cost-product-name', 'Baby Yoda Figurine');
    await page.fill('#cost-product-desc', '0.2mm layer, tree supports');
    await page.fill('#cost-actual-cost', '250');

    const [saveRes] = await Promise.all([
        page.waitForResponse(resp => resp.url().includes('/api/products') && resp.status() === 200),
        page.click('#cost-save-product-btn'),
    ]);
    const saveJson = await saveRes.json();
    console.log('Product saved:', JSON.stringify(saveJson));

    await page.waitForTimeout(600);

    // 2. Products tab: verify product appears
    await page.click('[data-tab="products"]');
    await page.waitForTimeout(600);
    const prodText = await page.$eval('.inventory-table tbody tr', tr => tr.innerText.replace(/\n/g, ' | '));
    console.log('Product row:', prodText.slice(0, 250));

    // 3. Invoices tab: create invoice from product
    await page.click('[data-tab="invoices"]');
    await page.waitForTimeout(400);
    await page.click('#create-invoice-btn');
    await page.waitForTimeout(300);

    await page.fill('#inv-customer', 'John Doe');
    await page.click('#inv-add-item-btn');
    await page.waitForTimeout(200);

    // Select product in invoice
    const prodSelect = await page.$('.inv-product-select');
    const prodOption = await prodSelect.$eval('option:nth-child(2)', o => o.value);
    await prodSelect.selectOption({ value: prodOption });
    await page.waitForTimeout(200);

    await page.fill('.inv-product-qty', '2');
    await page.waitForTimeout(200);

    // Save invoice
    const [invRes] = await Promise.all([
        page.waitForResponse(resp => resp.url().includes('/api/invoices') && resp.status() === 200),
        page.click('#save-invoice-btn'),
    ]);
    const invJson = await invRes.json();
    console.log('Invoice saved:', JSON.stringify(invJson));

    await page.waitForTimeout(500);

    // View invoice
    await page.click('[data-tab="invoices"]');
    await page.waitForTimeout(400);
    const viewBtn = await page.$('#invoices-list .inventory-table tbody tr:first-child button:has-text("View")');
    if (viewBtn) {
        await viewBtn.click();
        await page.waitForTimeout(400);
        const printBody = await page.textContent('#invoice-print-body');
        console.log('Invoice preview:', printBody.replace(/\n/g, ' | ').slice(0, 400));
    }

    await browser.close();
})();
