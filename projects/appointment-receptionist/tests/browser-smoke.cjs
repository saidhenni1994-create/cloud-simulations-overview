const assert = require('node:assert/strict');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.DEMO_URL || 'http://127.0.0.1:8161';
const nextSlot = index => {
  const date = new Date((Math.floor(Date.now() / 1800000) + 2 + index) * 1800000);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

async function test() {
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {
    executablePath: process.env.CHROMIUM_PATH,
  } : {});
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1050}});
    page.setDefaultTimeout(8000);
    const showStatus = message => page.getByRole('status').getByText(message, {exact: true}).waitFor();
    await page.goto(origin);
    await page.getByLabel('Password').fill(process.env.ADMIN_PASSWORD);
    await page.getByRole('button', {name: 'Sign in'}).click();
    await showStatus('Signed in');
    const bookings = page.locator('#bookings tr');
    let count = 0;
    for (const [index, patient, clinic] of [
      [0, 'Patient-A', 'Clinic-1'], [1, 'Patient-B', 'Clinic-2'], [48, 'Patient-C', 'Clinic-1'],
      [49, 'Patient-A', 'Clinic-2'], [96, 'Patient-B', 'Clinic-1'],
    ]) {
      await page.locator('#booking [name=patient]').selectOption(patient);
      await page.locator('#booking [name=provider]').selectOption(clinic);
      await page.locator('#booking [name=slot]').fill(nextSlot(index));
      await page.getByRole('button', {name: 'Book', exact: true}).click();
      await page.waitForFunction(size => document.querySelectorAll('#bookings tr').length === size, ++count);
    }
    await bookings.filter({hasText: 'Patient-B'}).filter({hasText: 'Clinic-2'}).getByRole('button', {name: 'Reschedule'}).click();
    await page.locator('#change [name=slot]').fill(nextSlot(50));
    await page.getByRole('button', {name: 'Save new time'}).click();
    await showStatus('Appointment rescheduled');
    await bookings.filter({hasText: 'Patient-C'}).getByRole('button', {name: 'Cancel', exact: true}).click();
    await showStatus('Appointment cancelled');
    await page.locator('#search').fill('patient-c');
    await page.waitForFunction(() => document.querySelectorAll('#bookings tr').length === 1);
    await page.locator('#state').selectOption('booked');
    await page.getByText('No appointments match these filters.').waitFor();
    await page.getByRole('button', {name: 'Clear filters'}).click();
    await page.locator('#statuses').getByRole('button', {name: /cancelled/}).click();
    await page.waitForFunction(() => document.querySelector('#state').value === 'cancelled' &&
      document.querySelectorAll('#bookings tr').length === 1);
    await page.getByRole('button', {name: 'Clear filters'}).click();
    await page.locator('#dates button').first().click();
    await page.waitForFunction(() => Boolean(document.querySelector('#day').value));
    await page.getByRole('button', {name: 'Clear filters'}).click();
    await page.getByRole('button', {name: 'Dispatch due notifications'}).click();
    await showStatus('Due notifications dispatched');
    assert.equal(await bookings.count(), 5);
    if (process.env.CAPTURE) await page.screenshot({path: 'screenshot.png', fullPage: true});
    await page.setViewportSize({width: 390, height: 850});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    if (process.env.CAPTURE) await page.screenshot({path: 'screenshot-mobile.png', fullPage: true});
    await page.getByRole('button', {name: 'Sign out'}).click();
    assert.equal(await page.getByRole('heading', {name: 'Booking analytics'}).isVisible(), false);
    console.log('Booking, rescheduling, cancellation, search, chart filters, notifications and sign-out passed.');
  } finally {
    await browser.close();
  }
}
test().catch(error => { console.error(error); process.exitCode = 1; });
