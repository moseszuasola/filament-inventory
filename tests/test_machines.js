const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // 1. Default printers visible
    const text = await page.textContent('#machines-grid');
    const hasPrinters = text.includes('Bambu A1') && text.includes('Creality K2 Plus');
    console.log('Printers visible:', hasPrinters ? '✅' : '❌');

    // 2. Assign spool to Slot 1
    const slotCards = await page.locator('#machines-grid .card').first().locator('[onclick^="openSlotAssign"]').all();
    await slotCards[0].click();
    await page.waitForTimeout(400);
    console.log('Picker modal open:', await page.isVisible('#slot-assign-modal') ? '✅' : '❌');

    await page.click('#slot-assign-results .picker-card:first-child');
    await page.waitForTimeout(800);

    // 3. Verify via API
    const apiResult = await page.evaluate(async () => {
        const res = await fetch('/api/machines/1');
        return await res.json();
    });
    const slot1 = apiResult.slots_data.find(s => s.slot_number === 1);
    console.log('Spool assigned:', slot1?.spool_id ? '✅ ' + slot1.spool_id : '❌');

    // 4. Reload and verify UI
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1000);
    const reloaded = await page.textContent('#machines-grid');
    console.log('Persisted after reload:', reloaded.includes('%') ? '✅' : '❌');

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
