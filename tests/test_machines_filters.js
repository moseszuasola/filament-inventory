const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // 1. Check renamed printers
    const text = await page.textContent('#machines-grid');
    console.log('Has Office:', text.includes('Office') ? '✅' : '❌');
    console.log('Has Sala:', text.includes('Sala') ? '✅' : '❌');
    console.log('Has A1 Mini:', text.includes('A1 Mini') ? '✅' : '❌');
    console.log('Has K2 Plus:', text.includes('K2 Plus') ? '✅' : '❌');

    // 2. Open slot assign modal
    const slotCards = await page.locator('#machines-grid .card').first().locator('[onclick^="openSlotAssign"]').all();
    await slotCards[0].click();
    await page.waitForTimeout(400);
    console.log('Picker modal open:', await page.isVisible('#slot-assign-modal') ? '✅' : '❌');

    // 3. Check filters exist
    const hasSearch = await page.isVisible('#slot-assign-search');
    const hasBrand = await page.isVisible('#slot-assign-brand-filter');
    const hasMaterial = await page.isVisible('#slot-assign-material-filter');
    console.log('Search field:', hasSearch ? '✅' : '❌');
    console.log('Brand filter:', hasBrand ? '✅' : '❌');
    console.log('Material filter:', hasMaterial ? '✅' : '❌');

    // 4. Test search filter
    await page.fill('#slot-assign-search', 'Black');
    await page.waitForTimeout(300);
    const cardCount = await page.locator('#slot-assign-results .picker-card').count();
    console.log('Cards after "Black" search:', cardCount > 0 && cardCount < 50 ? '✅ (' + cardCount + ')' : '❌');

    // 5. Clear search and test brand filter
    await page.fill('#slot-assign-search', '');
    await page.selectOption('#slot-assign-brand-filter', 'Kingroon');
    await page.waitForTimeout(300);
    const kingroonCards = await page.locator('#slot-assign-results .picker-card').count();
    console.log('Kingroon cards:', kingroonCards > 0 ? '✅ (' + kingroonCards + ')' : '❌');

    // 6. Assign first visible spool
    await page.click('#slot-assign-results .picker-card:first-child');
    await page.waitForTimeout(800);

    // Verify via API
    const apiResult = await page.evaluate(async () => {
        const res = await fetch('/api/machines/1');
        return await res.json();
    });
    const slot1 = apiResult.slots_data.find(s => s.slot_number === 1);
    console.log('Spool assigned:', slot1?.spool_id ? '✅ ' + slot1.spool_id : '❌');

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
