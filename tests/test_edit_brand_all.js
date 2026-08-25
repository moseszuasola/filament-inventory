const { chromium } = require('playwright');
(async () => {
    const browser = await chromium.launch({ headless: true });
    const page = await browser.newPage();
    await page.goto('http://127.0.0.1:5001');
    await page.waitForTimeout(1500);

    await page.click('[data-tab="inventory"]');
    await page.waitForTimeout(500);

    const rows = await page.$$eval('.inventory-table tbody tr', (trs) =>
        trs.map((tr, idx) => ({
            idx,
            brand: tr.innerText.split('\t')[1]?.split(' ')[0] || '',
            text: tr.innerText.slice(0, 120),
        }))
    );

    const tests = [
        { name: 'Non-catalog (FU Labs)', matcher: (r) => r.brand?.toUpperCase().includes('FU') },
        { name: 'Non-catalog (FilamentWorks)', matcher: (r) => r.brand?.toUpperCase().includes('FILAMENTWORKS') },
        { name: 'Catalog (Polymaker)', matcher: (r) => r.brand?.toUpperCase().includes('POLYMAKER') },
    ];

    for (const t of tests) {
        const target = rows.find(t.matcher);
        if (!target) {
            console.log(`⚠️ SKIP ${t.name}: no matching row`);
            continue;
        }
        const editBtns = await page.$$('button:has-text("Edit")');
        await editBtns[target.idx].click();
        await page.waitForTimeout(400);

        const brandSelect = await page.$eval('#brand-select', el => el.value);
        const brandInput = await page.$eval('#spool-brand', el => el.value);
        const spoolId = await page.$eval('[name="spool_id"]', el => el.value);

        const ok = brandInput?.trim() && brandInput.includes(target.brand);
        console.log(`${ok ? '✅' : '❌'} ${t.name}: brand-select=${brandSelect}, brand=${brandInput}, id=${spoolId}`);

        // Close modal
        await page.click('#add-inventory-modal .close');
        await page.waitForTimeout(200);
    }

    await browser.close();
})();
