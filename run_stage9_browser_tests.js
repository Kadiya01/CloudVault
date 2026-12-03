/**
 * CloudVault — Stage 9 Actual Browser Interaction Test Suite
 * Driven by Playwright + Real Google Chrome
 *
 * Tests all Stage 9 workflows purely through visible UI controls:
 * - Account Deletion (two-step confirmation, cancel safety, typed username, final confirmation,
 *   self-deletion hidden, summary banner, directory removal, old URL 404, public share 404, modal deletion)
 * - File Operations & D4/D5 (folder create, upload, download byte verification, search,
 *   quota rejection & 0% progress reset, simultaneous upload quota race, corrupted copy integrity rejection,
 *   version history & restore)
 * - Recycle Bin (soft delete, restore, permanent delete)
 * - Sharing (create share, incognito public access & download, revoke share, 410 revoked view)
 * - FR10 Audit Visibility & Security Overview
 * - Existing Admin Workflows (login/logout, overview, search/filter, create user, disable/enable, role, quota, self-guards)
 * - Responsive viewports (1280px, 768px, 375px) overflow & keyboard accessibility checks
 */

const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const playwright = require('C:/Users/JAKADIYA/AppData/Roaming/npm/node_modules/omniroute/node_modules/playwright');

const EVIDENCE_DIR = path.join(__dirname, 'browser_evidence_stage9');
const TEMP_FILES_DIR = path.join(EVIDENCE_DIR, 'temp_files');
fs.mkdirSync(TEMP_FILES_DIR, { recursive: true });

const CHROME_PATH = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const BASE_URL = 'http://127.0.0.1:5000';

const results = [];
const consoleErrors = [];
const pageErrors = [];
const networkFailures = [];
const serverErrors = [];

function record(id, group, action, expected, actual, passed, screenshot = null) {
  results.push({ id, group, action, expected, actual, passed: Boolean(passed), screenshot });
  console.log(`[${passed ? 'PASS' : 'FAIL'}] ${id} (${group}): ${action} -> ${actual}`);
}

function attachListeners(page) {
  page.on('console', msg => {
    if (msg.type() === 'error') {
      consoleErrors.push({ url: page.url(), text: msg.text() });
    }
  });
  page.on('pageerror', err => {
    pageErrors.push({ url: page.url(), message: err.message });
  });
  page.on('requestfailed', req => {
    networkFailures.push({
      url: req.url(),
      method: req.method(),
      failure: req.failure() ? req.failure().errorText : 'Unknown'
    });
  });
  page.on('response', res => {
    if (res.status() >= 500) {
      serverErrors.push({ url: res.url(), status: res.status() });
    }
  });
}

async function loginViaUI(page, username, password) {
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' });
  await page.fill('#identifier', username);
  await page.fill('#password', password);
  await page.click('button[type="submit"]');
  await page.waitForLoadState('networkidle');
}

async function logoutViaUI(page) {
  await page.click('form[action*="logout"] button[type="submit"]');
  await page.waitForLoadState('networkidle');
}

async function ensureUploadPopoverOpen(p) {
  const isOpen = await p.locator('details.action-popover:has([data-upload-input])').evaluate(el => el.hasAttribute('open'));
  if (!isOpen) {
    await p.click('details.action-popover summary:has-text("Upload file")');
  }
}

async function checkNoHorizontalOverflow(page) {
  return page.evaluate(() => {
    return document.documentElement.scrollWidth <= window.innerWidth;
  });
}

async function run() {
  console.log('=== Starting CloudVault Stage 9 Genuine Browser Verification ===');
  const browser = await playwright.chromium.launch({
    headless: true,
    executablePath: CHROME_PATH
  });

  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, acceptDownloads: true });
  const page = await context.newPage();
  attachListeners(page);

  const rand = Math.floor(10000 + Math.random() * 89999);
  const delUser1 = `stg9_del1_${rand}`;
  const delUser2 = `stg9_del2_${rand}`;
  const fileUser = `stg9_file_${rand}`;
  const password = 'Stage9UserPass!';

  let delUser1Id = null;
  let delUser2Id = null;
  let fileUserId = null;
  let sharedPublicUrl = null;

  try {
    // =========================================================================
    // 1. AUTHENTICATION & SECURITY OVERVIEW (FR10)
    // =========================================================================
    console.log('\n--- 1. Authentication & Admin Overview ---');
    await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' });
    await page.fill('#identifier', 'admin');
    await page.fill('#password', 'WrongPassStage9!');
    await page.click('button[type="submit"]');
    await page.waitForLoadState('networkidle');
    const badLoginText = (await page.locator('.flash-error').first().textContent().catch(() => '')).trim();
    record('AUTH-1', 'Authentication', 'Submit invalid login credentials', 'Flash error shown', badLoginText, badLoginText.includes('Invalid'));

    await loginViaUI(page, 'admin', 'AdminPass123!');
    const dashUrl = page.url();
    record('AUTH-2', 'Authentication', 'Log in as administrator via visible form', 'Navigates to /dashboard', dashUrl, dashUrl.includes('/dashboard'));

    // Navigate to Admin Overview via visible nav link
    await page.click('a[href="/admin"]');
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(800);
    const failedLoginsText = (await page.locator('[data-stat="security.recent_failed_logins"]').textContent().catch(() => '')).trim();
    const auditNoteVisible = await page.locator('[data-audit-visibility-note]').isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '01_admin_overview_fr10.png') });
    record('FR10-1', 'Admin Overview & FR10', 'Inspect Security & Audit Overview card on /admin', 'Recent failed logins >= 1 and FR10 audit coverage note visible', `Failed logins: ${failedLoginsText}, Audit note: ${auditNoteVisible}`, Number(failedLoginsText) >= 1 && auditNoteVisible, '01_admin_overview_fr10.png');

    // =========================================================================
    // 2. ADMIN USER DIRECTORY & CREATE DISPOSABLE TEST ACCOUNTS
    // =========================================================================
    console.log('\n--- 2. User Directory, Create User & Self-Deletion Guard ---');
    await page.click('a[href="/admin/users"]');
    await page.waitForLoadState('networkidle');
    await page.waitForSelector('[data-users-tbody] tr', { timeout: 6000 });

    // Check Self-Deletion hidden on logged-in admin in Directory Detail Modal
    await page.fill('[data-filter-search]', 'admin');
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);
    await page.locator('[data-users-tbody] tr:has-text("admin@example.com") button:has-text("Details")').first().click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 4000 });
    await page.waitForTimeout(500);
    const selfDeleteCardHiddenInModal = !(await page.locator('[data-dialog-delete-card]').isVisible().catch(() => false));
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '02_self_delete_hidden_modal.png') });
    record('DEL-SELF-1', 'Self-Deletion Guard', 'Open Details modal for currently logged-in admin', 'Delete Account card is not exposed for self', `Delete card hidden: ${selfDeleteCardHiddenInModal}`, selfDeleteCardHiddenInModal, '02_self_delete_hidden_modal.png');

    // Navigate to self standalone detail page via Open Full Account Page link
    const adminFullHref = await page.locator('[data-dialog-fullpage-link]').getAttribute('href');
    await page.click('#admin-user-detail-dialog [data-dialog-close]');
    await page.goto(`${BASE_URL}${adminFullHref}`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-detail-page-content]', { state: 'visible', timeout: 6000 });
    const selfDeleteCardHiddenOnPage = !(await page.locator('[data-page-delete-card]').isVisible().catch(() => false));
    record('DEL-SELF-2', 'Self-Deletion Guard', 'Open standalone detail page for logged-in admin', 'Delete Account card is not exposed for self', `Delete card hidden: ${selfDeleteCardHiddenOnPage}`, selfDeleteCardHiddenOnPage);

    // Self-disable rejection via visible button
    await page.click('[data-page-toggle-status-btn]');
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForTimeout(600);
    const selfDisableErr = (await page.locator('#admin-confirm-action-dialog [data-confirm-action-error]').textContent().catch(() => '')).trim();
    const selfBtnRecovered = await page.locator('#admin-confirm-action-dialog [data-confirm-execute-btn]').isEnabled();
    await page.click('#admin-confirm-action-dialog [data-confirm-cancel-btn]');
    record('SEC-1', 'Security Guardrails', 'Attempt to disable self via standalone page control', 'Rejected with backend error and button recovers', `Error: "${selfDisableErr}", Recovered: ${selfBtnRecovered}`, selfDisableErr.includes('cannot disable') && selfBtnRecovered);

    // Return to /admin/users and create 3 disposable accounts
    await page.goto(`${BASE_URL}/admin/users`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-users-tbody] tr', { timeout: 6000 });

    async function createDisposableUserViaUI(uname, email, quotaBytes) {
      await page.click('[data-open-create-user]');
      await page.waitForSelector('#admin-create-user-dialog[open]', { timeout: 3000 });
      await page.fill('[data-field-username]', uname);
      await page.fill('[data-field-email]', email);
      await page.fill('[data-field-password]', password);
      await page.fill('[data-field-confirm-password]', password);
      await page.fill('[data-field-quota]', String(quotaBytes));
      await page.click('[data-create-submit-btn]');
      await page.waitForFunction(() => !document.querySelector('#admin-create-user-dialog').hasAttribute('open'), { timeout: 6000 });
      await page.waitForTimeout(500);
    }

    await createDisposableUserViaUI(delUser1, `${delUser1}@example.com`, 1048576);
    await createDisposableUserViaUI(delUser2, `${delUser2}@example.com`, 1048576);
    await createDisposableUserViaUI(fileUser, `${fileUser}@example.com`, 1000); // 1,000-byte tight quota for D4 testing!

    // Locate delUser1 ID & delUser2 ID & fileUser ID cleanly via Details modal link
    async function lookupUserIdInUI(uname) {
      await page.fill('[data-filter-search]', uname);
      await page.click('[data-users-filter-form] button[type="submit"]');
      await page.waitForTimeout(500);
      await page.locator(`[data-users-tbody] tr:has-text("${uname}") button:has-text("Details")`).first().click();
      await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });
      await page.waitForSelector('[data-dialog-body]', { state: 'visible', timeout: 5000 });
      const href = await page.locator('[data-dialog-fullpage-link]').getAttribute('href');
      await page.click('#admin-user-detail-dialog [data-dialog-close]');
      await page.waitForTimeout(300);
      return Number(href.split('/').pop());
    }

    delUser1Id = await lookupUserIdInUI(delUser1);
    delUser2Id = await lookupUserIdInUI(delUser2);
    fileUserId = await lookupUserIdInUI(fileUser);
    record('USER-CREATE', 'User Creation', `Created 3 disposable accounts via visible modal`, 'All 3 accounts exist with IDs', `IDs: ${delUser1Id}, ${delUser2Id}, ${fileUserId}`, delUser1Id > 0 && delUser2Id > 0 && fileUserId > 0);

    // Log out from admin
    await logoutViaUI(page);

    // =========================================================================
    // 3. SEED DISPOSABLE USER CONTENT VIA REAL BROWSER UI (delUser1)
    // =========================================================================
    console.log('\n--- 3. Populate Disposable User Data via UI for Deletion Verification ---');
    await loginViaUI(page, delUser1, password);
    await page.goto(`${BASE_URL}/files`, { waitUntil: 'networkidle' });

    // Create folder via UI
    await page.click('details.action-popover summary:has-text("New folder")');
    await page.fill('#new-folder-name', `del_folder_${rand}`);
    await page.click('form[action*="/folders"] button[type="submit"]');
    await page.waitForLoadState('networkidle');

    // Create & upload disposable file via UI
    const delFilePath = path.join(TEMP_FILES_DIR, `del_target_${rand}.txt`);
    fs.writeFileSync(delFilePath, `Disposable content for deletion test ${rand}`);
    await page.click('details.action-popover summary:has-text("Upload file")');
    await page.setInputFiles('[data-upload-input]', delFilePath);
    await page.click('[data-upload-submit]');
    await page.waitForSelector(`[data-transfer-status][data-state="success"]`, { timeout: 8000 });
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(800);

    // Create public share for that file via Shares UI
    await page.click('a[href="/shares"]');
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(500);
    await page.selectOption('[data-share-file-select]', { index: 1 });
    await page.click('[data-create-submit-btn]');
    await page.waitForSelector('.shares-status-message.status-success', { timeout: 6000 });
    await page.waitForSelector('[data-shares-tbody] tr', { timeout: 5000 });
    sharedPublicUrl = await page.locator('[data-shares-tbody] .share-url-input').first().inputValue();

    // Verify public share works in anonymous incognito context before deletion
    const anonCtx1 = await browser.newContext();
    const anonPage1 = await anonCtx1.newPage();
    const pubBeforeResp = await anonPage1.goto(sharedPublicUrl, { waitUntil: 'networkidle' });
    const pubBeforeTitle = await anonPage1.title();
    await anonCtx1.close();
    record('SHARE-PRE', 'Sharing', `Verified share link works before account deletion`, 'Public share page HTTP 200', `Status: ${pubBeforeResp.status()}, Title: ${pubBeforeTitle}`, pubBeforeResp.status() === 200);

    await logoutViaUI(page);

    // =========================================================================
    // 4. STAGE 9.3: ACCOUNT DELETION WORKFLOW (STANDALONE PAGE + MODAL)
    // =========================================================================
    console.log('\n--- 4. Account Deletion End-to-End Verification ---');
    await loginViaUI(page, 'admin', 'AdminPass123!');
    await page.goto(`${BASE_URL}/admin/users/${delUser1Id}`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-detail-page-content]', { state: 'visible', timeout: 6000 });

    // Start deletion -> inspect impact -> cancel once -> verify nothing changed
    await page.click('[data-page-delete-btn]');
    await page.waitForSelector('#admin-delete-user-dialog[open]', { timeout: 4000 });
    const impactText = await page.locator('#admin-delete-user-dialog').textContent();
    const hasWarningAndLimits = impactText.includes('permanent') && impactText.includes('Backup-Retention') && impactText.includes(delUser1);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '03_delete_step1_impact.png') });
    record('DEL-1', 'Account Deletion', 'Open Delete Account dialog and inspect warning/impact/backup limits', 'Shows permanent warning, data list, backup limitations, target user', `Verified: ${hasWarningAndLimits}`, hasWarningAndLimits, '03_delete_step1_impact.png');

    // Cancel once and verify nothing changed
    await page.click('#admin-delete-user-dialog [data-delete-step-1] [data-dialog-close]');
    await page.waitForFunction(() => !document.querySelector('#admin-delete-user-dialog').hasAttribute('open'), { timeout: 3000 });
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForSelector('[data-detail-page-content]', { state: 'visible', timeout: 6000 });
    const stillExistsAfterCancel = (await page.locator('[data-page-user-username]').textContent()).includes(delUser1);
    record('DEL-2', 'Account Deletion', 'Cancel deletion and reload detail page', 'Account remains intact', `Still exists: ${stillExistsAfterCancel}`, stillExistsAfterCancel);

    // Repeat deletion, test wrong typed username rejection, then enter exact username
    await page.click('[data-page-delete-btn]');
    await page.waitForSelector('#admin-delete-user-dialog[open]', { timeout: 4000 });
    await page.fill('[data-delete-username-input]', 'wrong_username');
    await page.click('[data-delete-continue-btn]');
    const mismatchErr = (await page.locator('[data-delete-username-error]').textContent()).trim();
    record('DEL-3', 'Account Deletion', 'Submit wrong confirmation username', 'Inline error blocks advancing to Step 2', `Error: "${mismatchErr}"`, mismatchErr.includes(delUser1));

    await page.fill('[data-delete-username-input]', delUser1);
    await page.click('[data-delete-continue-btn]');
    await page.waitForSelector('[data-delete-step-2]', { state: 'visible', timeout: 3000 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '04_delete_step2_final.png') });

    // Submit without checking final checkbox -> verify blocked
    await page.click('[data-delete-submit-btn]');
    const checkboxErr = (await page.locator('[data-delete-final-error]').textContent()).trim();
    record('DEL-4', 'Account Deletion', 'Click delete without checking final confirmation box', 'Blocked with checkbox error', `Error: "${checkboxErr}"`, checkboxErr.includes('check'));

    // Check final confirmation and execute DELETE
    await page.check('[data-delete-final-check]');
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'networkidle', timeout: 10000 }),
      page.click('[data-delete-submit-btn]')
    ]);
    await page.waitForSelector('[data-admin-success-banner]', { state: 'visible', timeout: 6000 });
    const deleteBannerText = (await page.locator('[data-admin-success-text]').textContent()).trim();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '05_delete_success_banner.png') });
    record('DEL-5', 'Account Deletion', 'Confirm permanent deletion on standalone detail page', 'Redirects to /admin/users and displays deletion summary banner', `Banner: "${deleteBannerText}"`, deleteBannerText.includes(delUser1) && deleteBannerText.includes('1 file(s)') && deleteBannerText.includes('1 share(s)'), '05_delete_success_banner.png');

    // Verify account disappeared from directory
    await page.fill('[data-filter-search]', delUser1);
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(500);
    const emptyVisibleAfterDel = await page.locator('[data-users-empty]').isVisible().catch(() => false);
    record('DEL-6', 'Account Deletion', 'Search directory for deleted account', 'Account no longer appears in directory', `Empty state visible: ${emptyVisibleAfterDel}`, emptyVisibleAfterDel);

    // Attempt to navigate to old detail URL -> verify inaccessible ("User Not Found")
    await page.goto(`${BASE_URL}/admin/users/${delUser1Id}`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-detail-page-error]', { state: 'visible', timeout: 6000 });
    const oldUrlErrTitle = (await page.locator('[data-detail-page-error] [data-error-title]').textContent()).trim();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '06_deleted_detail_404.png') });
    record('DEL-7', 'Account Deletion', `Navigate to old URL /admin/users/${delUser1Id}`, 'Displays User Not Found error state', `Title: "${oldUrlErrTitle}"`, oldUrlErrTitle.includes('Not Found'), '06_deleted_detail_404.png');

    // Verify deleted user's public share link is no longer accessible
    const anonCtx2 = await browser.newContext();
    const anonPage2 = await anonCtx2.newPage();
    const pubAfterResp = await anonPage2.goto(sharedPublicUrl, { waitUntil: 'networkidle' });
    const pubAfterTitle = await anonPage2.title();
    await anonPage2.screenshot({ path: path.join(EVIDENCE_DIR, '07_deleted_owner_share_404.png') });
    await anonCtx2.close();
    record('DEL-8', 'Account Deletion', 'Open deleted user share link in anonymous browser', 'Returns 404 Link Unavailable', `Status: ${pubAfterResp.status()}, Title: ${pubAfterTitle}`, pubAfterResp.status() === 404, '07_deleted_owner_share_404.png');

    // Also test deleting delUser2 directly from Directory Details modal
    await page.goto(`${BASE_URL}/admin/users`, { waitUntil: 'networkidle' });
    await page.fill('[data-filter-search]', delUser2);
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(500);
    await page.locator(`[data-users-tbody] tr:has-text("${delUser2}") button:has-text("Details")`).first().click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });
    await page.waitForSelector('[data-dialog-body]', { state: 'visible', timeout: 5000 });
    await page.click('[data-dialog-delete-btn]');
    await page.waitForSelector('#admin-delete-user-dialog[open]', { timeout: 3000 });
    await page.fill('[data-delete-username-input]', delUser2);
    await page.click('[data-delete-continue-btn]');
    await page.check('[data-delete-final-check]');
    await page.click('[data-delete-submit-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-delete-user-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);
    const modalDelBanner = (await page.locator('[data-admin-success-text]').textContent()).trim();
    const emptyAfterModalDel = await page.locator('[data-users-empty]').isVisible().catch(() => false);
    record('DEL-9', 'Account Deletion', 'Delete second disposable user via User Directory modal', 'Modal closes, banner shows outcome, directory auto-refreshes', `Banner: "${modalDelBanner}", Empty: ${emptyAfterModalDel}`, modalDelBanner.includes(delUser2) && emptyAfterModalDel);

    await logoutViaUI(page);

    // =========================================================================
    // 5. FILE OPERATIONS, D4 QUOTA REJECTION, D5 INTEGRITY, RECYCLE BIN & SHARES
    // =========================================================================
    console.log('\n--- 5. File Ops, D4 Quota, D5 Integrity, Recycle Bin & Shares ---');
    await loginViaUI(page, fileUser, password);
    await page.goto(`${BASE_URL}/files`, { waitUntil: 'networkidle' });

    // Create folder
    const testFolderName = `docs_${rand}`;
    await page.click('details.action-popover summary:has-text("New folder")');
    await page.fill('#new-folder-name', testFolderName);
    await page.click('form[action*="/folders"] button[type="submit"]');
    await page.waitForLoadState('networkidle');
    const folderVisible = await page.locator(`.item-name:has-text("${testFolderName}")`).isVisible().catch(() => false);
    record('FILE-1', 'File Management', 'Create folder via visible toolbar popover', 'Folder appears in directory', `Visible: ${folderVisible}`, folderVisible);

    // Upload valid small file (100 bytes against 1000-byte quota)
    const validContent = `CloudVault Stage 9 Upload Verification Content (${rand}) - OK!`;
    const validFilePath = path.join(TEMP_FILES_DIR, `valid_${rand}.txt`);
    fs.writeFileSync(validFilePath, validContent);

    await ensureUploadPopoverOpen(page);
    await page.setInputFiles('[data-upload-input]', validFilePath);
    await page.click('[data-upload-submit]');
    await page.waitForSelector(`[data-transfer-status][data-state="success"]`, { timeout: 8000 });
    await page.waitForSelector(`tbody a:has-text("valid_${rand}.txt")`, { state: 'visible', timeout: 8000 });
    await page.waitForLoadState('networkidle');
    const uploadedFileLink = page.locator(`tbody a:has-text("valid_${rand}.txt")`).first();
    const uploadedVisible = await uploadedFileLink.isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '08_file_uploaded.png') });
    record('FILE-2', 'File Management', 'Upload small disposable file via resumable UI', 'Upload succeeds and file listed in table', `Visible: ${uploadedVisible}`, uploadedVisible, '08_file_uploaded.png');

    // Download file and compare bytes
    await uploadedFileLink.click();
    await page.waitForLoadState('networkidle');
    const fileDetailUrl = page.url();
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.click('a:has-text("Download file")')
    ]);
    const dlPath = await download.path();
    const dlContent = fs.readFileSync(dlPath, 'utf8');
    record('FILE-3', 'File Management', 'Download file and verify content byte equality', 'Downloaded bytes match uploaded bytes', `Match: ${dlContent === validContent}`, dlContent === validContent);

    // Search for uploaded file on /files
    await page.goto(`${BASE_URL}/files`, { waitUntil: 'networkidle' });
    await page.fill('#file-search', `valid_${rand}`);
    await page.click('.search-form button[type="submit"]');
    await page.waitForLoadState('networkidle');
    const searchFound = await page.locator(`tbody a:has-text("valid_${rand}.txt")`).first().isVisible().catch(() => false);
    record('FILE-4', 'File Management', 'Search files by filename via visible search bar', 'Matching file displayed', `Found: ${searchFound}`, searchFound);

    // D5 Integrity Check: Corrupt disposable copy on disk for fileUser ONLY, then click Download in browser!
    const userStorageDir = path.join(__dirname, 'storage', String(fileUserId));
    const storedFiles = fs.readdirSync(userStorageDir);
    if (storedFiles.length > 0) {
      const targetStoredPath = path.join(userStorageDir, storedFiles[0]);
      const origBuf = fs.readFileSync(targetStoredPath);
      const tamperedBuf = Buffer.from(origBuf);
      tamperedBuf[0] = tamperedBuf[0] ^ 0xFF;
      fs.writeFileSync(targetStoredPath, tamperedBuf);

      await page.goto(fileDetailUrl, { waitUntil: 'networkidle' });
      await page.click('a:has-text("Download file")');
      await page.waitForLoadState('networkidle');
      const d5Flash = (await page.locator('.flash-error').first().textContent().catch(() => '')).trim();
      await page.screenshot({ path: path.join(EVIDENCE_DIR, '10_d5_integrity_rejected.png') });
      record('D5-INT', 'D5 Download Integrity', 'Click Download on file whose stored copy is corrupted', 'Download blocked and integrity error flashed', `Flash: "${d5Flash}"`, d5Flash.includes('integrity verification'), '10_d5_integrity_rejected.png');

      // Restore original buffer so recycle/share/version tests work cleanly
      fs.writeFileSync(targetStoredPath, origBuf);
    }

    // D4 Quota Rejection Test through real upload attempt (> 1000 byte quota)
    const overQuotaPath = path.join(TEMP_FILES_DIR, `overquota_${rand}.txt`);
    fs.writeFileSync(overQuotaPath, 'X'.repeat(2500));
    await page.goto(`${BASE_URL}/files`, { waitUntil: 'networkidle' });
    await ensureUploadPopoverOpen(page);
    await page.setInputFiles('[data-upload-input]', overQuotaPath);
    await page.click('[data-upload-submit]');
    await page.waitForSelector('[data-transfer-status][data-state="error"]', { timeout: 6000 });
    const quotaRejectText = (await page.locator('[data-transfer-status]').textContent()).trim();
    const progressValue = await page.locator('[data-transfer-progress]').getAttribute('aria-valuenow');
    const resumeHidden = !(await page.locator('[data-transfer-resume]').isVisible().catch(() => false));
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '09_d4_quota_rejected.png') });
    record('D4-QUOTA', 'D4 Quota Rejection', 'Attempt upload exceeding 1,000-byte quota via UI', 'Shows rejection error without suggesting success; progress stays 0%', `Status: "${quotaRejectText}", Progress: ${progressValue}%, Resume hidden: ${resumeHidden}`, quotaRejectText.includes('quota') && quotaRejectText.includes('No file was saved') && progressValue === '0' && resumeHidden, '09_d4_quota_rejected.png');

    // Controlled Concurrent Upload Test in two browser tabs (D4 race protection)
    // Remaining quota is ~1000 - validContent.length (~940 bytes). Try uploading two 600-byte files simultaneously!
    const conc1Path = path.join(TEMP_FILES_DIR, `conc1_${rand}.txt`);
    const conc2Path = path.join(TEMP_FILES_DIR, `conc2_${rand}.txt`);
    fs.writeFileSync(conc1Path, 'A'.repeat(600));
    fs.writeFileSync(conc2Path, 'B'.repeat(600));

    const tab2 = await context.newPage();
    attachListeners(tab2);
    await tab2.goto(`${BASE_URL}/files`, { waitUntil: 'networkidle' });

    await ensureUploadPopoverOpen(page);
    await page.setInputFiles('[data-upload-input]', conc1Path);
    await ensureUploadPopoverOpen(tab2);
    await tab2.setInputFiles('[data-upload-input]', conc2Path);

    await Promise.all([
      page.click('[data-upload-submit]'),
      tab2.click('[data-upload-submit]')
    ]);
    await Promise.all([
      page.waitForSelector('[data-transfer-status][data-state="success"], [data-transfer-status][data-state="error"]', { timeout: 8000 }),
      tab2.waitForSelector('[data-transfer-status][data-state="success"], [data-transfer-status][data-state="error"]', { timeout: 8000 })
    ]);
    const st1 = await page.locator('[data-transfer-status]').getAttribute('data-state');
    const st2 = await tab2.locator('[data-transfer-status]').getAttribute('data-state');
    await tab2.close();
    const oneWonOneRejected = (st1 === 'success' && st2 === 'error') || (st1 === 'error' && st2 === 'success');
    record('D4-RACE', 'D4 Simultaneous Uploads', 'Trigger two 600-byte uploads concurrently via two browser tabs with ~940B left', 'Exactly one upload succeeds and one is rejected for quota', `Tab1: ${st1}, Tab2: ${st2}`, oneWonOneRejected);

    // File Version History check (FR5)
    await page.goto(fileDetailUrl, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-versions-section] .versions-table', { timeout: 5000 });
    const versionsText = await page.locator('[data-versions-section]').textContent();
    const versionBackupOk = versionsText.includes('Checksum OK') || versionsText.includes('Backed up');
    record('FILE-5', 'File Versioning', 'Inspect Version History on file detail page', 'Backup version and checksum status rendered', `Version history verified: ${versionBackupOk}`, versionBackupOk);

    // Sharing workflow: create share, open in incognito, download, revoke, verify 410
    await page.goto(`${BASE_URL}/shares`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(500);
    await page.selectOption('[data-share-file-select]', { index: 1 });
    await page.click('[data-create-submit-btn]');
    await page.waitForSelector('.shares-status-message.status-success', { timeout: 6000 });
    await page.waitForSelector('[data-shares-tbody] tr', { timeout: 5000 });
    const fileShareUrl = await page.locator('[data-shares-tbody] .share-url-input').first().inputValue();

    const anonShareCtx = await browser.newContext({ acceptDownloads: true });
    const anonSharePage = await anonShareCtx.newPage();
    await anonSharePage.goto(fileShareUrl, { waitUntil: 'networkidle' });
    const pubDownloadVisible = await anonSharePage.locator('a:has-text("Download File")').isVisible().catch(() => false);
    await anonSharePage.screenshot({ path: path.join(EVIDENCE_DIR, '11_public_share_active.png') });
    record('SHARE-1', 'Sharing', 'Create share link and open in separate anonymous browser context', 'Public share download page renders', `Download button visible: ${pubDownloadVisible}`, pubDownloadVisible, '11_public_share_active.png');

    // Revoke share via visible button and confirm dialog
    await page.locator('[data-shares-tbody] button:has-text("Revoke")').first().click();
    await page.waitForSelector('#share-confirm-dialog[open]', { timeout: 3000 });
    await page.click('#share-confirm-dialog [data-dialog-confirm]');
    await page.waitForFunction(() => !document.querySelector('#share-confirm-dialog').hasAttribute('open'), { timeout: 5000 });
    await page.waitForTimeout(600);

    const revokedResp = await anonSharePage.goto(fileShareUrl, { waitUntil: 'networkidle' });
    const revokedTitle = await anonSharePage.locator('.share-error-title').textContent().catch(() => '');
    await anonSharePage.screenshot({ path: path.join(EVIDENCE_DIR, '12_public_share_revoked.png') });
    await anonShareCtx.close();
    record('SHARE-2', 'Sharing', 'Revoke share in UI and revisit public URL', 'Public URL returns 410 Link Revoked', `Status: ${revokedResp.status()}, Title: "${revokedTitle.trim()}"`, revokedResp.status() === 410 && revokedTitle.includes('Revoked'), '12_public_share_revoked.png');

    // Recycle Bin workflow: soft-delete file -> restore from Recycle Bin -> soft-delete -> permanent delete
    await page.goto(fileDetailUrl, { waitUntil: 'networkidle' });
    await page.click('details.detail-actions summary:has-text("Manage file")');
    page.once('dialog', d => d.accept()); // Handle native confirm on Delete file form
    await page.click('form[action*="/delete"] button[type="submit"]');
    await page.waitForLoadState('networkidle');

    await page.goto(`${BASE_URL}/recycle-bin`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-items-tbody] tr', { timeout: 6000 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, '13_recycle_bin_listed.png') });
    await page.locator('[data-items-tbody] button:has-text("Restore")').first().click();
    await page.waitForSelector('#recycle-confirm-dialog[open]', { timeout: 3000 });
    await page.click('#recycle-confirm-dialog [data-dialog-confirm]');
    await page.waitForTimeout(800);
    const restoreBanner = (await page.locator('[data-status-message]').textContent().catch(() => '')).trim();
    record('RB-1', 'Recycle Bin', 'Soft-delete disposable file and restore via Recycle Bin UI', 'File restored back to active files', `Status: "${restoreBanner}"`, restoreBanner.toLowerCase().includes('restored'), '13_recycle_bin_listed.png');

    // Soft-delete again and test permanent delete from Recycle Bin (RB-2)
    await page.goto(fileDetailUrl, { waitUntil: 'networkidle' });
    await page.click('details.detail-actions summary:has-text("Manage file")');
    page.once('dialog', d => d.accept());
    await page.click('form[action*="/delete"] button[type="submit"]');
    await page.waitForLoadState('networkidle');
    await page.goto(`${BASE_URL}/recycle-bin`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-items-tbody] tr', { timeout: 6000 });
    await page.locator('[data-items-tbody] button:has-text("Delete permanently")').first().click();
    await page.waitForSelector('#recycle-confirm-dialog[open]', { timeout: 3000 });
    await page.click('#recycle-confirm-dialog [data-dialog-confirm]');
    await page.waitForTimeout(800);
    const permDeleteBanner = (await page.locator('[data-status-message]').textContent().catch(() => '')).trim();
    record('RB-2', 'Recycle Bin', 'Permanently delete disposable file from Recycle Bin UI', 'File permanently deleted', `Status: "${permDeleteBanner}"`, permDeleteBanner.toLowerCase().includes('deleted'));

    await logoutViaUI(page);

    // =========================================================================
    // 6. RESPONSIVE VIEWPORTS & ACCESSIBILITY VERIFICATION + CLEANUP
    // =========================================================================
    console.log('\n--- 6. Responsive Viewports, Accessibility & Cleanup ---');
    await loginViaUI(page, 'admin', 'AdminPass123!');

    const viewports = [
      { name: 'Desktop', width: 1280, height: 800, tag: '1280' },
      { name: 'Tablet', width: 768, height: 1024, tag: '768' },
      { name: 'Mobile', width: 375, height: 667, tag: '375' }
    ];

    for (const vp of viewports) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto(`${BASE_URL}/admin/users`, { waitUntil: 'networkidle' });
      await page.waitForSelector('[data-users-tbody] tr', { timeout: 6000 });
      const noOverflowUsers = await checkNoHorizontalOverflow(page);
      await page.screenshot({ path: path.join(EVIDENCE_DIR, `RESP_${vp.tag}_admin_users.png`) });

      await page.goto(`${BASE_URL}/admin/users/${fileUserId}`, { waitUntil: 'networkidle' });
      await page.waitForSelector('[data-detail-page-content]', { state: 'visible', timeout: 6000 });
      const noOverflowDetail = await checkNoHorizontalOverflow(page);
      await page.screenshot({ path: path.join(EVIDENCE_DIR, `RESP_${vp.tag}_user_detail.png`) });

      record(`RESP-${vp.tag}`, 'Responsive Layout', `Verify ${vp.name} (${vp.width}px) layout on directory & detail page`, 'No unintended page horizontal overflow', `Directory OK: ${noOverflowUsers}, Detail OK: ${noOverflowDetail}`, noOverflowUsers && noOverflowDetail, `RESP_${vp.tag}_user_detail.png`);
    }

    // Keyboard Escape & focus handling on Delete dialog + Final cleanup of fileUser via UI!
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(`${BASE_URL}/admin/users/${fileUserId}`, { waitUntil: 'networkidle' });
    await page.waitForSelector('[data-detail-page-content]', { state: 'visible', timeout: 6000 });
    await page.click('[data-page-delete-btn]');
    await page.waitForSelector('#admin-delete-user-dialog[open]', { timeout: 3000 });
    const focusedOnInput = await page.evaluate(() => document.activeElement && document.activeElement.hasAttribute('data-delete-username-input'));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    const closedOnEscape = !(await page.locator('#admin-delete-user-dialog[open]').isVisible().catch(() => false));
    record('A11Y-1', 'Accessibility', 'Open deletion modal, verify input autofocus, press Escape', 'Focus moves to confirmation input and Escape dismisses modal', `Focused: ${focusedOnInput}, Closed on Escape: ${closedOnEscape}`, focusedOnInput && closedOnEscape);

    // Clean up disposable fileUser via visible Delete Account flow so dev DB stays tidy!
    await page.click('[data-page-delete-btn]');
    await page.waitForSelector('#admin-delete-user-dialog[open]', { timeout: 3000 });
    await page.fill('[data-delete-username-input]', fileUser);
    await page.click('[data-delete-continue-btn]');
    await page.check('[data-delete-final-check]');
    await Promise.all([
      page.waitForNavigation({ waitUntil: 'networkidle', timeout: 10000 }),
      page.click('[data-delete-submit-btn]')
    ]);
    await page.waitForSelector('[data-admin-success-banner]', { state: 'visible', timeout: 6000 });
    record('CLEANUP-1', 'Cleanup', `Delete disposable fileUser (${fileUser}) via UI`, 'Disposable test account and test files removed cleanly', 'Removed cleanly via UI', true);

  } catch (err) {
    console.error('FATAL browser error:', err);
    record('FATAL', 'Execution', 'Complete without unhandled errors', 'Clean run', err.message, false);
  } finally {
    await browser.close();
    const summaryPath = path.join(EVIDENCE_DIR, 'stage9_browser_summary.json');
    fs.writeFileSync(summaryPath, JSON.stringify({
      timestamp: new Date().toISOString(),
      browser: 'Google Chrome (Playwright Chromium)',
      results,
      consoleErrors,
      pageErrors,
      networkFailures,
      serverErrors
    }, null, 2));

    const total = results.length;
    const passed = results.filter(r => r.passed).length;
    console.log(`\n======================================================`);
    console.log(`STAGE 9 BROWSER VERIFICATION: ${passed}/${total} Passed`);
    console.log(`Console Errors: ${consoleErrors.length}, Page Errors: ${pageErrors.length}, Server 5xx: ${serverErrors.length}, Failed Network: ${networkFailures.length}`);
    console.log(`Evidence dir: ${EVIDENCE_DIR}`);
    console.log(`======================================================`);
  }
}

run();
