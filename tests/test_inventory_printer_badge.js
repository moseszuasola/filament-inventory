const { chromium } = require('playwright');
const { execSync } = require('child_process');

(async () => {
    // Restart server to ensure clean DB connections
    execSync('pkill -f "python3 app.py" 2>/dev/null; sleep 1; cd /Volumes/WorkFiles/AI/filament-inventory && python3 app.py > /tmp/fi_server.log 2>&1 &');
    await new Promise(r => setTimeout(r, 2500));

    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();

    // Assign FW-080926-53 to Office printer
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1000);
    await page.evaluate(async () => {
        await fetch('/api/machines/1/slots/1', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ spool_id: 'FW-080926-53' }),
        });
    });
    await page.waitForTimeout(800);

    // Reload and go to inventory
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);
    await page.click('[data-tab="inventory"]');
    await page.waitForTimeout(800);

    // Search for assigned spool
    await page.fill('#inventory-filter', 'FW-080926-53');
    await page.waitForTimeout(300);

    const rowText = await page.$eval('.inventory-table tbody tr', tr => tr.innerText.replace(/\n/g, ' | '));
    console.log('Row:', rowText);
    console.log('Printer badge:', rowText.includes('🖨️ Office') ? '✅' : '❌');
    console.log('Location "In Office":', rowText.includes('In Office') ? '✅' : '❌');

    // Test "In Printers" filter
    await page.fill('#inventory-filter', '');
    await page.waitForTimeout(200);
    await page.click('#inventory-printer-filter-btn');
    await page.waitForTimeout(600);
    const printerRows = await page.locator('.inventory-table tbody tr').count();
    console.log('In Printers rows:', printerRows);
    console.log('Only printer spools:', printerRows === 1 ? '✅' : '❌');

    // Test "Show All" restores
    await page.click('#inventory-printer-filter-btn');
    await page.waitForTimeout(300);
    const allRows = await page.locator('.inventory-table tbody tr').count();
    console.log('Show All rows:', allRows, allRows > 1 ? '✅' : '❌');

    // Clean up
    await page.evaluate(async () => {
        await fetch('/api/machines/1/slots/1', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ spool_id: null }),
        });
    });

    await browser.close();
})();
