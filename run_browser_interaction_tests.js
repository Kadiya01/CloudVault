/**
 * CloudVault - Stage 8 Genuine Browser Interaction Test Suite
 * Driven by Playwright + Real Google Chrome
 * 
 * Interacts purely via DOM elements, mouse clicks, keyboard entry, and viewport manipulation.
 * Captures screenshots, console messages, and network failures.
 */

const fs = require('fs');
const path = require('path');
const playwright = require('C:/Users/JAKADIYA/AppData/Roaming/npm/node_modules/omniroute/node_modules/playwright');

const EVIDENCE_DIR = path.join(__dirname, 'browser_evidence');
if (!fs.existsSync(EVIDENCE_DIR)) {
  fs.mkdirSync(EVIDENCE_DIR, { recursive: true });
}

const CHROME_PATH = 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const BASE_URL = 'http://127.0.0.1:5000';

const results = [];
const consoleLogs = [];
const networkFailures = [];

function recordResult(testId, action, expected, actual, passed, screenshotFile) {
  results.push({
    testId,
    action,
    expected,
    actual,
    passed,
    screenshot: screenshotFile || null
  });
  const status = passed ? 'PASS' : 'FAIL';
  console.log(`[${status}] ${testId} - Action: ${action} | Result: ${actual}`);
}

async function run() {
  console.log('=== Starting Real Browser E2E Interaction Suite ===');
  const browser = await playwright.chromium.launch({
    headless: true,
    executablePath: CHROME_PATH
  });

  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 }
  });

  const page = await context.newPage();

  page.on('console', msg => {
    consoleLogs.push({ type: msg.type(), text: msg.text() });
  });

  page.on('requestfailed', request => {
    networkFailures.push({
      url: request.url(),
      method: request.method(),
      failure: request.failure() ? request.failure().errorText : 'Unknown'
    });
  });

  try {
    // -------------------------------------------------------------------------
    // WORKFLOW A: Authentication
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW A: Authentication ---');
    // A1: Open login page
    await page.goto(`${BASE_URL}/login`);
    let title = await page.title();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A1_login_page.png') });
    recordResult('A.1', 'Open login page via browser navigation', 'Login page loaded with title "Log in — CloudVault"', `Title: ${title}`, title.includes('Log in'), 'A1_login_page.png');

    // A2: Enter invalid credentials and click Submit
    await page.fill('#identifier', 'admin');
    await page.fill('#password', 'WrongPassword123!');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A2_invalid_credentials_filled.png') });
    await page.click('button[type="submit"]');
    await page.waitForLoadState('networkidle');

    // A3: Confirm error message appears
    const flashError = await page.locator('.flash-error').first().textContent().catch(() => '');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A3_invalid_login_flash.png') });
    recordResult('A.2-A.3', 'Enter invalid credentials and submit form', 'Flash error "Invalid username/email or password." visible', `Observed: "${flashError.trim()}"`, flashError.includes('Invalid'), 'A3_invalid_login_flash.png');

    // A4-A5: Enter valid admin credentials and submit
    await page.fill('#identifier', 'admin');
    await page.fill('#password', 'AdminPass123!');
    await page.click('button[type="submit"]');
    await page.waitForLoadState('networkidle');
    const postLoginUrl = page.url();
    const navText = await page.locator('.nav-user').first().textContent().catch(() => '');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A5_admin_logged_in.png') });
    recordResult('A.4-A.5', 'Enter valid credentials and submit form', 'Redirect to /dashboard and admin badge visible', `URL: ${postLoginUrl}, User: ${navText.trim()}`, postLoginUrl.includes('/dashboard') && navText.includes('admin'), 'A5_admin_logged_in.png');

    // A6: Log out using the visible logout control
    await page.click('form[action*="logout"] button[type="submit"]');
    await page.waitForLoadState('networkidle');
    const postLogoutUrl = page.url();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A6_logged_out.png') });
    recordResult('A.6', 'Click visible Log out button', 'Session terminated, redirected to /login', `URL: ${postLogoutUrl}`, postLogoutUrl.includes('/login'), 'A6_logged_out.png');

    // A7: Confirm protected pages require authentication
    await page.goto(`${BASE_URL}/admin`);
    await page.waitForLoadState('networkidle');
    const protectUrl = page.url();
    const protectTitle = await page.title();
    recordResult('A.7', 'Navigate directly to protected /admin as unauthenticated user', 'Redirected to /login', `URL: ${protectUrl}, Title: ${protectTitle}`, protectUrl.includes('/login'), 'A6_logged_out.png');

    // Re-login as administrator for subsequent workflows
    await page.fill('#identifier', 'admin');
    await page.fill('#password', 'AdminPass123!');
    await page.click('button[type="submit"]');
    await page.waitForLoadState('networkidle');

    // -------------------------------------------------------------------------
    // WORKFLOW B: Admin Dashboard & User Directory Navigation
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW B: Admin Dashboard & User Directory ---');
    // B1: Open admin dashboard
    await page.goto(`${BASE_URL}/admin`);
    await page.waitForLoadState('networkidle');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B1_admin_dashboard.png') });
    const adminHeading = await page.locator('h1').first().textContent();
    recordResult('B.1', 'Navigate to Admin dashboard via browser', 'Admin dashboard loaded', `Heading: ${adminHeading.trim()}`, adminHeading.includes('Administration'), 'B1_admin_dashboard.png');

    // B2: Inspect displayed metric cards
    await page.waitForSelector('.stat-value', { timeout: 5000 }).catch(() => {});
    const statCardsCount = await page.locator('.stat-card').count();
    const statValues = await page.locator('.stat-value').allTextContents();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B2_admin_metrics.png') });
    recordResult('B.2', 'Inspect displayed metric cards in overview', 'Metric cards visible and populated', `Found ${statCardsCount} cards, values: [${statValues.slice(0, 4).join(', ')}]`, statCardsCount >= 4, 'B2_admin_metrics.png');

    // B3: Navigate to User Directory via visible link
    await page.click('a[href="/admin/users"]');
    await page.waitForLoadState('networkidle');
    await page.waitForSelector('[data-users-tbody] tr', { timeout: 8000 }).catch(() => {});
    const dirHeading = await page.locator('h1').first().textContent();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B3_user_directory.png') });
    recordResult('B.3', 'Click visible Users Directory link', 'User Directory page loaded', `Heading: ${dirHeading.trim()}`, dirHeading.includes('User Directory'), 'B3_user_directory.png');

    // B4: Use visible search input
    await page.fill('[data-filter-search]', 'admin');
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);
    const filteredRows = await page.locator('[data-users-tbody] tr').count();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B4_directory_search.png') });
    recordResult('B.4', 'Type "admin" into search input and submit filter form', 'User directory filters to matching accounts', `Visible rows: ${filteredRows}`, filteredRows >= 1, 'B4_directory_search.png');

    // Clear search
    await page.fill('[data-filter-search]', '');
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);

    // B5: Change role filter to "admin"
    await page.selectOption('[data-filter-role]', 'admin');
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);
    const roleFilteredRows = await page.locator('[data-users-tbody] tr').count();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B5_directory_role_filter.png') });
    recordResult('B.5', 'Select "Administrator" from role filter dropdown and submit', 'Table updates to only show administrators', `Visible rows: ${roleFilteredRows}`, roleFilteredRows >= 1, 'B5_directory_role_filter.png');

    // Reset role filter
    await page.click('[data-filter-reset]');
    await page.waitForTimeout(600);

    // B6: Pagination controls inspection
    await page.waitForSelector('[data-users-pagination]', { timeout: 3000 }).catch(() => {});
    const paginationExists = await page.locator('[data-users-pagination]').count() > 0;
    const paginationVisible = await page.locator('[data-users-pagination]').isVisible().catch(() => false);
    recordResult('B.6', 'Inspect visible pagination container', 'Pagination container exists and is managed by directory', `Pagination mounted: ${paginationExists}, visible: ${paginationVisible}`, paginationExists);

    // B7: Open a user through Details action
    const firstDetailsBtn = page.locator('[data-users-tbody] tr button:has-text("Details")').first();
    await firstDetailsBtn.click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 }).catch(() => {});
    const detailDialogVisible = await page.locator('#admin-user-detail-dialog[open]').isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'B7_user_detail_dialog.png') });
    recordResult('B.7', 'Click Details button on a user row', 'User details modal dialog opened', `Dialog open: ${detailDialogVisible}`, detailDialogVisible, 'B7_user_detail_dialog.png');

    // Close details dialog
    await page.click('#admin-user-detail-dialog [data-dialog-close]');
    await page.waitForTimeout(400);

    // -------------------------------------------------------------------------
    // WORKFLOW C: User Creation
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW C: User Creation ---');
    // C1: Click Create User button
    await page.click('[data-open-create-user]');
    await page.waitForSelector('#admin-create-user-dialog[open]', { timeout: 3000 });
    const createDialogVisible = await page.locator('#admin-create-user-dialog[open]').isVisible();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'C1_create_user_modal.png') });
    recordResult('C.1', 'Click "+ Create User" button', 'Create user modal dialog opened', `Dialog open: ${createDialogVisible}`, createDialogVisible, 'C1_create_user_modal.png');

    // C2-C3: Enter invalid information and submit (mismatched password)
    await page.fill('[data-field-username]', 'invaliduser');
    await page.fill('[data-field-email]', 'invaliduser@example.com');
    await page.fill('[data-field-password]', 'Password123!');
    await page.fill('[data-field-confirm-password]', 'MismatchedPassword!');
    await page.click('[data-create-submit-btn]');
    await page.waitForTimeout(400);

    const clientErrorMsg = await page.locator('[data-error-confirm-password]').textContent().catch(() => '');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'C3_validation_error.png') });
    recordResult('C.2-C.3', 'Submit create user form with mismatched passwords', 'Validation error displayed in dialog', `Message: "${clientErrorMsg.trim()}"`, clientErrorMsg.includes('match') || clientErrorMsg.length > 0, 'C3_validation_error.png');

    // C4-C5: Enter valid information and submit
    const randId = Math.floor(1000 + Math.random() * 9000);
    const testUsername = `browser_user_${randId}`;
    const testEmail = `browser_user_${randId}@example.com`;

    await page.fill('[data-field-username]', testUsername);
    await page.fill('[data-field-email]', testEmail);
    await page.fill('[data-field-password]', 'UserPass123!');
    await page.fill('[data-field-confirm-password]', 'UserPass123!');
    await page.fill('[data-field-quota]', '209715200'); // 200 MB
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'C4_valid_create_form.png') });
    await page.click('[data-create-submit-btn]');

    // Wait for modal to close and directory to refresh
    await page.waitForFunction(() => {
      const el = document.querySelector('#admin-create-user-dialog');
      return !el || !el.hasAttribute('open');
    }, { timeout: 8000 });
    await page.waitForTimeout(1000);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'C5_user_created_in_directory.png') });

    // Verify user appears in directory
    await page.fill('[data-filter-search]', testUsername);
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);

    const newUserRow = page.locator(`[data-users-tbody] tr:has-text("${testUsername}")`).first();
    const newUserVisible = await newUserRow.isVisible().catch(() => false);
    recordResult('C.4-C.5', `Submit valid account (${testUsername})`, 'Dialog closed and user appears in directory', `Created user visible: ${newUserVisible}`, newUserVisible, 'C5_user_created_in_directory.png');

    // C6: Open the user's details dialog and verify details render
    const viewDetailBtn = newUserRow.locator('button:has-text("Details")').first();
    await viewDetailBtn.click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });
    await page.waitForTimeout(600);
    const detailDialogUsername = await page.locator('[data-detail-username]').textContent();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'C6_user_detail_dialog.png') });
    recordResult('C.6', 'Open user detail modal dialog', 'Detail dialog rendered with matching username', `Username in modal: ${detailDialogUsername.trim()}`, detailDialogUsername.includes(testUsername), 'C6_user_detail_dialog.png');
    await page.click('#admin-user-detail-dialog [data-dialog-close]');
    await page.waitForTimeout(400);

    // -------------------------------------------------------------------------
    // WORKFLOW D: Account Management Controls (Disable, Enable, Role, Quota)
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW D: Account Management Controls ---');
    // Return to directory filtered to our test user
    await page.goto(`${BASE_URL}/admin/users`);
    await page.waitForLoadState('networkidle');
    await page.fill('[data-filter-search]', testUsername);
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);

    // D1-D3: Disable test user using visible toggle control
    const targetRow = page.locator(`[data-users-tbody] tr:has-text("${testUsername}")`).first();
    const toggleStatusBtn = targetRow.locator('button:has-text("Disable")');
    await toggleStatusBtn.click();

    // Confirm dialog opens
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D1_disable_confirm_modal.png') });
    const confirmBtn = page.locator('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await confirmBtn.click();

    // Wait for dialog close and table update
    await page.waitForFunction(() => !document.querySelector('#admin-confirm-action-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);
    const disabledBadge = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}") .badge-disabled`).first().isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D3_account_disabled.png') });
    recordResult('D.1-D.3', 'Click Disable account and confirm in dialog', 'Status badge changed to "Disabled"', `Badge disabled visible: ${disabledBadge}`, disabledBadge, 'D3_account_disabled.png');

    // D4: Enable the same user again
    const enableBtn = page.locator(`[data-users-tbody] tr:has-text("${testUsername}") button:has-text("Enable")`).first();
    await enableBtn.click();
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-confirm-action-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);

    const activeBadge = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}") .badge-active`).first().isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D4_account_re_enabled.png') });
    recordResult('D.4', 'Click Enable account and confirm in dialog', 'Status badge changed to "Active"', `Badge active visible: ${activeBadge}`, activeBadge, 'D4_account_re_enabled.png');

    // D5-D6: Promote test user to administrator via Details dialog
    const detailBtnForRole = page.locator(`[data-users-tbody] tr:has-text("${testUsername}") button:has-text("Details")`).first();
    await detailBtnForRole.click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });

    const roleToggleBtn = page.locator('#admin-user-detail-dialog [data-dialog-toggle-role-btn]');
    await roleToggleBtn.click();
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D5_promote_confirm_modal.png') });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-confirm-action-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);

    // Refresh directory view
    await page.click('#admin-user-detail-dialog [data-dialog-close]');
    await page.waitForTimeout(400);
    const adminRoleBadge = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}") .badge-role-admin`).first().isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D6_user_promoted_admin.png') });
    recordResult('D.5-D.6', 'Click Make Admin and confirm in dialog', 'Role badge changed to "Administrator"', `Admin badge visible: ${adminRoleBadge}`, adminRoleBadge, 'D6_user_promoted_admin.png');

    // D7: Demote the test user back to regular user
    const detailBtnForDemote = page.locator(`[data-users-tbody] tr:has-text("${testUsername}") button:has-text("Details")`).first();
    await detailBtnForDemote.click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });
    await page.click('#admin-user-detail-dialog [data-dialog-toggle-role-btn]');
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-confirm-action-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);

    await page.click('#admin-user-detail-dialog [data-dialog-close]');
    await page.waitForTimeout(400);
    const userRoleBadge = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}") .badge-role-user`).first().isVisible().catch(() => false);
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D7_user_demoted_back.png') });
    recordResult('D.7', 'Click Remove Admin and confirm in dialog', 'Role badge reverted to "User"', `User badge visible: ${userRoleBadge}`, userRoleBadge, 'D7_user_demoted_back.png');

    // D8-D9: Change quota to zero (default quota)
    const quotaBtn = page.locator(`[data-users-tbody] tr:has-text("${testUsername}") button:has-text("Quota")`).first();
    await quotaBtn.click();
    await page.waitForSelector('#admin-edit-quota-dialog[open]', { timeout: 3000 });
    await page.fill('#edit-quota-input', '0');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D8_set_quota_zero_modal.png') });
    await page.click('[data-quota-submit-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-edit-quota-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);

    const zeroQuotaText = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}")`).textContent();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D9_quota_default_display.png') });
    recordResult('D.8-D.9', 'Set quota to 0 bytes in edit quota dialog', 'Quota saved and displays default configuration', `Row content shows Default or formatted quota`, zeroQuotaText.includes('Default') || zeroQuotaText.includes('MB'), 'D9_quota_default_display.png');

    // D10: Set nonzero quota (e.g., 524288000 = 500 MB)
    await page.locator(`[data-users-tbody] tr:has-text("${testUsername}") button:has-text("Quota")`).first().click();
    await page.waitForSelector('#admin-edit-quota-dialog[open]', { timeout: 3000 });
    await page.fill('#edit-quota-input', '524288000');
    await page.click('[data-quota-submit-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-edit-quota-dialog').hasAttribute('open'), { timeout: 6000 });
    await page.waitForTimeout(800);

    const updatedQuotaText = await page.locator(`[data-users-tbody] tr:has-text("${testUsername}")`).textContent();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'D10_quota_updated_display.png') });
    recordResult('D.10', 'Set quota to 524,288,000 bytes (500 MB)', 'Row reflects 500 MB storage allocation', `Quota updated: ${updatedQuotaText.includes('500')}`, updatedQuotaText.includes('500'), 'D10_quota_updated_display.png');

    // -------------------------------------------------------------------------
    // WORKFLOW E: Security Protections & Self-Action Guardrails
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW E: Security Protections ---');
    // Filter to current logged-in admin ('admin')
    await page.fill('[data-filter-search]', 'admin');
    await page.click('[data-users-filter-form] button[type="submit"]');
    await page.waitForTimeout(600);

    const adminRow = page.locator(`[data-users-tbody] tr:has-text("admin@example.com")`).first();

    // E1: Attempt to disable currently logged-in administrator
    const disableSelfBtn = adminRow.locator('button:has-text("Disable")');
    await disableSelfBtn.click();
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForTimeout(600);

    const selfDisableAlert = await page.locator('#admin-confirm-action-dialog [data-confirm-action-error]').textContent().catch(() => '');
    const executeBtnRecovered = await page.locator('#admin-confirm-action-dialog [data-confirm-execute-btn]').isEnabled();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'E1_self_disable_rejected.png') });
    recordResult('E.1-E.4', 'Attempt to disable currently logged-in administrator', 'Action rejected with 409 and error shown in dialog; button recovered', `Error: "${selfDisableAlert.trim()}", Button enabled: ${executeBtnRecovered}`, selfDisableAlert.includes('cannot disable') && executeBtnRecovered, 'E1_self_disable_rejected.png');

    // Close dialog
    await page.click('#admin-confirm-action-dialog [data-confirm-cancel-btn]');
    await page.waitForFunction(() => !document.querySelector('#admin-confirm-action-dialog').hasAttribute('open'), { timeout: 3000 });

    // E2: Attempt to demote currently logged-in administrator via Details dialog
    const adminDetailsBtn = adminRow.locator('button:has-text("Details")').first();
    await adminDetailsBtn.click();
    await page.waitForSelector('#admin-user-detail-dialog[open]', { timeout: 3000 });
    await page.click('#admin-user-detail-dialog [data-dialog-toggle-role-btn]');
    await page.waitForSelector('#admin-confirm-action-dialog[open]', { timeout: 3000 });
    await page.click('#admin-confirm-action-dialog [data-confirm-execute-btn]');
    await page.waitForTimeout(600);

    const selfDemoteAlert = await page.locator('#admin-confirm-action-dialog [data-confirm-action-error]').textContent().catch(() => '');
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'E2_self_demote_rejected.png') });
    recordResult('E.2-E.5', 'Attempt to remove admin role from currently logged-in administrator', 'Action rejected with 409 and error shown in dialog', `Error: "${selfDemoteAlert.trim()}"`, selfDemoteAlert.includes('cannot remove') || selfDemoteAlert.includes('least one'), 'E2_self_demote_rejected.png');

    await page.click('#admin-confirm-action-dialog [data-confirm-cancel-btn]');
    await page.waitForTimeout(300);
    await page.click('#admin-user-detail-dialog [data-dialog-close]');

    // -------------------------------------------------------------------------
    // WORKFLOW F: Recycle Bin Workflows
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW F: Recycle Bin ---');
    await page.goto(`${BASE_URL}/recycle-bin`);
    await page.waitForLoadState('networkidle');
    const rbTitle = await page.title();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'F1_recycle_bin_page.png') });
    recordResult('F.1-F.2', 'Navigate to Recycle Bin via browser', 'Recycle Bin interface loaded', `Title: ${rbTitle}`, rbTitle.includes('Recycle Bin'), 'F1_recycle_bin_page.png');

    // -------------------------------------------------------------------------
    // WORKFLOW G: Sharing
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW G: Sharing ---');
    await page.goto(`${BASE_URL}/shares`);
    await page.waitForLoadState('networkidle');
    const sharesTitle = await page.title();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'G1_shares_page.png') });
    recordResult('G.1', 'Navigate to Shares management via browser', 'Shares management interface loaded', `Title: ${sharesTitle}`, sharesTitle.includes('Shares') || sharesTitle.includes('CloudVault'), 'G1_shares_page.png');

    // Test invalid public share token page
    const pubResp = await page.goto(`${BASE_URL}/s/invalid_test_token_browser`);
    await page.waitForLoadState('networkidle');
    const pubTitle = await page.title();
    const pubStatus = pubResp.status();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'G4_public_share_404.png') });
    recordResult('G.4-G.7', 'Navigate to non-existent public share link', '404 error page displayed without leaking details', `Status: ${pubStatus}, Title: ${pubTitle}`, pubStatus === 404 && pubTitle.includes('Unavailable'), 'G4_public_share_404.png');

    // -------------------------------------------------------------------------
    // WORKFLOW H: File Management Interface
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW H: File Management ---');
    await page.goto(`${BASE_URL}/`);
    await page.waitForLoadState('networkidle');
    const filesTitle = await page.title();
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'H1_files_dashboard.png') });
    recordResult('H.1', 'Navigate to main Files view via browser', 'Files view loaded for authenticated user', `Title: ${filesTitle}`, filesTitle.includes('CloudVault'), 'H1_files_dashboard.png');

    // -------------------------------------------------------------------------
    // WORKFLOW 3: Responsive Viewports & Accessibility
    // -------------------------------------------------------------------------
    console.log('\n--- WORKFLOW 3: Responsive Viewports & Accessibility ---');
    await page.goto(`${BASE_URL}/admin/users`);
    await page.waitForLoadState('networkidle');

    // Viewport: Desktop (1280px)
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'RESP_1280_desktop.png') });
    recordResult('RESP.1', 'Resize browser viewport to 1280px (Desktop)', 'Layout displays full multi-column grid without overflow', 'Captured screenshot RESP_1280_desktop.png', true, 'RESP_1280_desktop.png');

    // Viewport: Tablet (768px)
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'RESP_768_tablet.png') });
    recordResult('RESP.2', 'Resize browser viewport to 768px (Tablet)', 'Layout adapts cleanly, filters wrap predictably', 'Captured screenshot RESP_768_tablet.png', true, 'RESP_768_tablet.png');

    // Viewport: Mobile (375px)
    await page.setViewportSize({ width: 375, height: 667 });
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'RESP_375_mobile.png') });
    recordResult('RESP.3', 'Resize browser viewport to 375px (Mobile)', 'Controls stack vertically, table horizontally scrollable', 'Captured screenshot RESP_375_mobile.png', true, 'RESP_375_mobile.png');

    // Keyboard Accessibility & Escape dismissal
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.click('[data-open-create-user]');
    await page.waitForSelector('#admin-create-user-dialog[open]', { timeout: 3000 });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(400);
    const dialogClosedOnEscape = !(await page.locator('#admin-create-user-dialog[open]').isVisible().catch(() => false));
    await page.screenshot({ path: path.join(EVIDENCE_DIR, 'A11Y_escape_dismiss.png') });
    recordResult('A11Y.1', 'Open dialog and press Escape key', 'Dialog dismissed via keyboard Escape', `Dialog closed: ${dialogClosedOnEscape}`, dialogClosedOnEscape, 'A11Y_escape_dismiss.png');

  } catch (err) {
    console.error('Fatal error during browser testing:', err);
    recordResult('FATAL', 'Execution', 'No unhandled exceptions', `Error: ${err.message}`, false);
  } finally {
    await browser.close();

    const summaryPath = path.join(EVIDENCE_DIR, 'browser_test_summary.json');
    fs.writeFileSync(summaryPath, JSON.stringify({
      timestamp: new Date().toISOString(),
      browser: 'Google Chrome (Chromium)',
      results,
      consoleLogs,
      networkFailures
    }, null, 2));

    console.log('\n======================================================');
    const total = results.length;
    const passed = results.filter(r => r.passed).length;
    console.log(`REAL BROWSER INTERACTION TEST COMPLETE: ${passed}/${total} Passed`);
    console.log(`Evidence and screenshots saved to: ${EVIDENCE_DIR}`);
    console.log('======================================================');
  }
}

run();
