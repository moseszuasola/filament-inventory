const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    // Go to inventory
    await page.click('[data-tab="inventory"]');
    await page.waitForTimeout(500);

    // Find a non-catalog spool (Elegoo or FU Labs)
    const rows = await page.$$eval('.inventory-table tbody tr', (trs) =>
        trs.map((tr) => ({
            brand: tr.innerText.split('\t')[1]?.split(' ')[0] || '',
            text: tr.innerText.slice(0, 120),
        }))
    );
    console.log('Looking for non-catalog brand...');
    const target = rows.find((r) => ['ELEGOO','FU','FilamentWorks'].some((b) => r.brand?.toUpperCase().includes(b)));
    if (!target) {
        console.log('No Elegoo/FU/FilamentWorks found:', rows.slice(0, 4));
        await browser.close();
        return;
    }
    console.log('Target row:', target.text);

    // Click Edit on the first matching row
    const editBtns = await page.$$('button:has-text("Edit")');
    for (let i = 0; i < Math.min(editBtns.length, rows.length); i++) {
        if (rows[i]?.brand?.toUpperCase().includes(target.brand.toUpperCase())) {
            await editBtns[i].click();
            break;
        }
    }
    await page.waitForTimeout(400);

    // Check brand field values
    const brandSelect = await page.$eval('#brand-select', el => el.value);
    const brandInput = await page.$eval('#spool-brand', el => el.value);
    const spoolIdInput = await page.$eval('[name="spool_id"]', el => el.value);
    console.log('brand-select:', brandSelect);
    console.log('spool-brand input:', brandInput);
    console.log('spool_id input:', spoolIdInput);

    if (brandInput && brandInput.trim()) {
        console.log('✅ PASS: Brand is preserved for non-catalog brand.');
    } else {
        console.log('❌ FAIL: Brand input is empty after edit open.');
    }

    await browser.close();
})();
