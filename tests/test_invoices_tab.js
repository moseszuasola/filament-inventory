const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Navigate to Invoices tab
    await page.click('[data-tab="invoices"]');
    await page.waitForTimeout(500);

    // Check empty state
    const emptyText = await page.textContent('#invoices-empty');
    console.log('Empty state:', emptyText?.trim());

    // Click New Invoice
    await page.click('#create-invoice-btn');
    await page.waitForTimeout(300);

    // Fill customer
    await page.fill('#inv-customer', 'Test Customer');
    await page.fill('#inv-email', 'test@example.com');

    // Add line item
    await page.click('#inv-add-item-btn');
    await page.waitForTimeout(200);
    await page.fill('.inv-item-desc', 'PLA Black Print');
    await page.fill('.inv-item-qty', '2');
    await page.fill('.inv-item-unit', '500');
    await page.fill('#inv-markup', '10');

    await page.waitForTimeout(300);

    // Save invoice
    const [response] = await Promise.all([
        page.waitForResponse(resp => resp.url().includes('/api/invoices') && resp.status() === 200),
        page.click('#save-invoice-btn'),
    ]);
    const json = await response.json();
    console.log('Save response:', JSON.stringify(json));

    // Wait for modal to close
    await page.waitForTimeout(600);

    // Check list
    await page.click('[data-tab="invoices"]');
    await page.waitForTimeout(500);

    const hasTable = await page.$('.inventory-table tbody tr') !== null;
    if (hasTable) {
        const tableText = await page.$eval('.inventory-table tbody tr', tr => tr.innerText.replace(/\n/g, ' | '));
        console.log('First invoice row:', tableText.slice(0, 250));

        // Click View in the invoices table specifically
        const viewBtn = await page.$('#invoices-list .inventory-table tbody tr:first-child button:has-text("View")');
        if (viewBtn) {
            await viewBtn.click();
            await page.waitForTimeout(400);
            const printBody = await page.textContent('#invoice-print-body');
            console.log('Print body preview:', printBody.replace(/\n/g, ' | ').slice(0, 350));
        }
    } else {
        console.log('No invoice table found after save.');
    }

    await browser.close();
})();
