// CloudVault Administration Console (Stage 7).
// Vanilla JavaScript only; minimal DOM manipulation and fetch API.
// Manages overview metrics, user directory, user detail views,
// and administrative account management (status, role, quota).
"use strict";

(function () {
    // =========================================================================
    // Shared Formatting & Badge Utilities
    // =========================================================================
    function formatBytes(bytes) {
        if (typeof bytes !== "number" || isNaN(bytes) || bytes < 0) {
            return "0 B";
        }
        if (bytes === 0) {
            return "0 B";
        }
        var k = 1024;
        var sizes = ["B", "KB", "MB", "GB", "TB", "PB"];
        var i = Math.floor(Math.log(bytes) / Math.log(k));
        if (i >= sizes.length) {
            i = sizes.length - 1;
        }
        var val = bytes / Math.pow(k, i);
        return (i === 0 ? val : val.toFixed(1)) + " " + sizes[i];
    }

    function formatDate(isoString) {
        if (!isoString) return "—";
        try {
            var d = new Date(isoString);
            if (isNaN(d.getTime())) return isoString;
            return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        } catch (e) {
            return isoString;
        }
    }

    function createBadge(type, label) {
        var span = document.createElement("span");
        span.className = "badge-status badge-" + type;
        span.textContent = label;
        return span;
    }

    function renderStatusBadge(isActive) {
        if (isActive === true || isActive === 1) {
            return createBadge("active", "Active");
        } else {
            return createBadge("disabled", "Disabled");
        }
    }

    function renderRoleBadge(role) {
        if (role === "admin") {
            return createBadge("role-admin", "Administrator");
        } else {
            return createBadge("role-user", "User");
        }
    }

    function handleApiAuthError(res, errData) {
        if (res.status === 401) {
            return "Authentication required. Please log in as an administrator.";
        }
        if (res.status === 403) {
            return "Access denied. Administrator privileges are required to perform this action.";
        }
        return (errData && errData.error) || (errData && errData.message) || ("Request failed with HTTP status " + res.status);
    }

    function getCsrfToken() {
        var csrfMeta = document.querySelector('meta[name="csrf-token"]');
        return csrfMeta ? csrfMeta.getAttribute("content") : "";
    }

    var DELETE_NOTICE_KEY = "cloudvault:adminDeleteNotice";

    function getCurrentAdminId(rootEl) {
        if (!rootEl) return null;
        var raw = rootEl.getAttribute("data-current-admin-id");
        if (!raw || isNaN(Number(raw))) return null;
        return Number(raw);
    }

    function showAlertBanner(bannerEl, textEl, message, variant) {
        if (!bannerEl || !textEl) return;
        bannerEl.className = "admin-alert-banner alert-" + (variant || "success");
        textEl.textContent = message;
        bannerEl.style.display = "flex";
        try {
            bannerEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
        } catch (e) {}
    }

    function formatDeletionOutcome(body, fallbackUsername) {
        var deletedUser = (body && body.deleted_user) || {};
        var uname = deletedUser.username || fallbackUsername || "User";
        var s = body && body.summary;
        var summaryParts = [];
        if (s && typeof s === "object") {
            summaryParts.push((s.files || 0) + " file(s)");
            summaryParts.push((s.file_versions || 0) + " version(s)");
            summaryParts.push((s.folders || 0) + " folder(s)");
            summaryParts.push((s.tags || 0) + " tag(s)");
            summaryParts.push((s.shares || 0) + " share(s)");
            summaryParts.push((s.upload_sessions || 0) + " upload session(s)");
        }
        var summaryText = summaryParts.length ? (" Removed: " + summaryParts.join(", ") + ".") : "";
        var cleanupComplete = !(body && (body.cleanup_complete === false || (body.cleanup_failures && body.cleanup_failures > 0)));
        if (!cleanupComplete) {
            var failures = (body && body.cleanup_failures) || 1;
            return {
                variant: "warning",
                message: (body.message || ("Account '" + uname + "' deleted from database, but physical cleanup failed.")) +
                    " Cleanup failures: " + failures +
                    ". Operator manual cleanup of remaining .deleting-* directories is required." + summaryText
            };
        }
        return {
            variant: "success",
            message: "Account '" + uname + "' was permanently deleted." + summaryText
        };
    }

    // =========================================================================
    // Generic Confirmation Dialog & Action Controller (Status & Role)
    // =========================================================================
    var confirmDialog = document.getElementById("admin-confirm-action-dialog");
    var confirmTitle = confirmDialog ? confirmDialog.querySelector("[data-confirm-action-title]") : null;
    var confirmDesc = confirmDialog ? confirmDialog.querySelector("[data-confirm-action-desc]") : null;
    var confirmWarningWrap = confirmDialog ? confirmDialog.querySelector("[data-confirm-action-warning]") : null;
    var confirmWarningHead = confirmDialog ? confirmDialog.querySelector("[data-confirm-warning-heading]") : null;
    var confirmWarningText = confirmDialog ? confirmDialog.querySelector("[data-confirm-warning-text]") : null;
    var confirmErrorAlert = confirmDialog ? confirmDialog.querySelector("[data-confirm-action-error]") : null;
    var confirmCancelBtn = confirmDialog ? confirmDialog.querySelector("[data-confirm-cancel-btn]") : null;
    var confirmExecuteBtn = confirmDialog ? confirmDialog.querySelector("[data-confirm-execute-btn]") : null;

    var pendingConfirmAction = null;
    var isExecutingAction = false;

    function openConfirmModal(config) {
        pendingConfirmAction = config;
        isExecutingAction = false;

        if (confirmTitle) confirmTitle.textContent = config.title || "Confirm Action";
        if (confirmDesc) confirmDesc.textContent = config.description || "Are you sure you want to proceed?";

        if (confirmWarningWrap) {
            if (config.warning) {
                confirmWarningWrap.style.display = "block";
                if (confirmWarningHead) confirmWarningHead.textContent = config.warningHeading || "Warning:";
                if (confirmWarningText) confirmWarningText.textContent = config.warning;
            } else {
                confirmWarningWrap.style.display = "none";
            }
        }

        if (confirmErrorAlert) {
            confirmErrorAlert.style.display = "none";
            confirmErrorAlert.textContent = "";
        }

        if (confirmExecuteBtn) {
            confirmExecuteBtn.textContent = config.buttonText || "Confirm";
            confirmExecuteBtn.className = "btn " + (config.buttonClass || "btn-primary");
            confirmExecuteBtn.disabled = false;
        }

        if (confirmDialog) {
            if (typeof confirmDialog.showModal === "function") {
                confirmDialog.showModal();
            } else {
                confirmDialog.setAttribute("open", "true");
            }
        }
    }

    function closeConfirmModal() {
        pendingConfirmAction = null;
        isExecutingAction = false;
        if (confirmDialog) {
            if (typeof confirmDialog.close === "function") {
                confirmDialog.close();
            } else {
                confirmDialog.removeAttribute("open");
            }
        }
    }

    if (confirmCancelBtn) {
        confirmCancelBtn.addEventListener("click", closeConfirmModal);
    }

    if (confirmExecuteBtn) {
        confirmExecuteBtn.addEventListener("click", function () {
            if (!pendingConfirmAction || isExecutingAction) return;
            var act = pendingConfirmAction;

            isExecutingAction = true;
            confirmExecuteBtn.disabled = true;
            confirmExecuteBtn.textContent = act.executingText || "Updating...";
            if (confirmErrorAlert) confirmErrorAlert.style.display = "none";

            var requestOptions = {
                method: act.method || "PATCH",
                headers: {
                    "Accept": "application/json",
                    "X-CSRF-Token": getCsrfToken()
                }
            };
            if (act.payload) {
                requestOptions.headers["Content-Type"] = "application/json";
                requestOptions.body = JSON.stringify(act.payload);
            }

            fetch("/api/admin/users/" + encodeURIComponent(act.userId), requestOptions)
            .then(function (res) {
                return res.json().then(function (body) {
                    return { status: res.status, ok: res.ok, body: body };
                }).catch(function () {
                    return { status: res.status, ok: res.ok, body: null };
                });
            })
            .then(function (response) {
                isExecutingAction = false;
                if (!response.ok) {
                    confirmExecuteBtn.disabled = false;
                    confirmExecuteBtn.textContent = act.buttonText || "Confirm";
                    var errMsg = (response.body && response.body.error) || handleApiAuthError({ status: response.status }, response.body);
                    if (confirmErrorAlert) {
                        confirmErrorAlert.textContent = errMsg;
                        confirmErrorAlert.style.display = "block";
                    }
                    return;
                }

                // Success
                closeConfirmModal();
                if (act.redirectOnSuccess) {
                    window.location.href = act.redirectOnSuccess;
                    return;
                }
                var updatedUser = response.body && response.body.data && response.body.data.user;
                if (typeof act.onSuccess === "function") {
                    act.onSuccess(updatedUser);
                }
            })
            .catch(function (err) {
                isExecutingAction = false;
                confirmExecuteBtn.disabled = false;
                confirmExecuteBtn.textContent = act.buttonText || "Confirm";
                if (confirmErrorAlert) {
                    confirmErrorAlert.textContent = err.message || "Network error. Could not reach server.";
                    confirmErrorAlert.style.display = "block";
                }
            });
        });
    }

    // =========================================================================
    // Generic Quota Editing Modal Controller
    // =========================================================================
    var quotaDialog = document.getElementById("admin-edit-quota-dialog");
    var quotaDialogUsername = quotaDialog ? quotaDialog.querySelector("[data-quota-dialog-username]") : null;
    var quotaForm = quotaDialog ? quotaDialog.querySelector("[data-edit-quota-form]") : null;
    var quotaField = quotaDialog ? quotaDialog.querySelector("[data-edit-quota-field]") : null;
    var quotaFormError = quotaDialog ? quotaDialog.querySelector("[data-quota-form-error]") : null;
    var quotaFieldError = quotaDialog ? quotaDialog.querySelector("[data-error-edit-quota]") : null;
    var quotaSubmitBtn = quotaDialog ? quotaDialog.querySelector("[data-quota-submit-btn]") : null;

    var pendingQuotaAction = null;
    var isSubmittingQuota = false;

    function openQuotaModal(user, onSuccess) {
        pendingQuotaAction = { user: user, onSuccess: onSuccess };
        isSubmittingQuota = false;

        if (quotaDialogUsername) {
            quotaDialogUsername.textContent = "User: " + (user.username || ("#" + user.id));
        }
        if (quotaField) {
            quotaField.value = String(user.quota_bytes !== undefined ? user.quota_bytes : 0);
        }
        if (quotaFormError) {
            quotaFormError.style.display = "none";
            quotaFormError.textContent = "";
        }
        if (quotaFieldError) {
            quotaFieldError.style.display = "none";
            quotaFieldError.textContent = "";
        }
        if (quotaSubmitBtn) {
            quotaSubmitBtn.disabled = false;
            quotaSubmitBtn.textContent = "Save Quota";
        }

        if (quotaDialog) {
            if (typeof quotaDialog.showModal === "function") {
                quotaDialog.showModal();
            } else {
                quotaDialog.setAttribute("open", "true");
            }
            if (quotaField) quotaField.focus();
        }
    }

    function closeQuotaModal() {
        pendingQuotaAction = null;
        isSubmittingQuota = false;
        if (quotaDialog) {
            if (typeof quotaDialog.close === "function") {
                quotaDialog.close();
            } else {
                quotaDialog.removeAttribute("open");
            }
        }
    }

    if (quotaDialog) {
        quotaDialog.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
            btn.addEventListener("click", closeQuotaModal);
        });
    }

    if (quotaForm) {
        quotaForm.addEventListener("submit", function (e) {
            e.preventDefault();
            if (!pendingQuotaAction || isSubmittingQuota) return;

            if (quotaFormError) quotaFormError.style.display = "none";
            if (quotaFieldError) quotaFieldError.style.display = "none";

            var rawValue = quotaField ? quotaField.value.trim() : "";
            if (rawValue === "") {
                if (quotaFieldError) {
                    quotaFieldError.textContent = "Quota is required. Enter 0 to use the configured system default.";
                    quotaFieldError.style.display = "block";
                }
                return;
            }

            if (!/^\d+$/.test(rawValue)) {
                if (quotaFieldError) {
                    quotaFieldError.textContent = "Quota must be a non-negative whole integer measured in bytes.";
                    quotaFieldError.style.display = "block";
                }
                return;
            }

            var quotaNum = Number(rawValue);
            if (!Number.isSafeInteger(quotaNum) || quotaNum < 0) {
                if (quotaFieldError) {
                    quotaFieldError.textContent = "Quota value is out of safe range.";
                    quotaFieldError.style.display = "block";
                }
                return;
            }

            isSubmittingQuota = true;
            if (quotaSubmitBtn) {
                quotaSubmitBtn.disabled = true;
                quotaSubmitBtn.textContent = "Saving...";
            }

            var act = pendingQuotaAction;

            fetch("/api/admin/users/" + encodeURIComponent(act.user.id), {
                method: "PATCH",
                headers: {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-CSRF-Token": getCsrfToken()
                },
                body: JSON.stringify({ quota_bytes: quotaNum })
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    return { status: res.status, ok: res.ok, body: body };
                }).catch(function () {
                    return { status: res.status, ok: res.ok, body: null };
                });
            })
            .then(function (response) {
                isSubmittingQuota = false;
                if (quotaSubmitBtn) {
                    quotaSubmitBtn.disabled = false;
                    quotaSubmitBtn.textContent = "Save Quota";
                }

                if (!response.ok) {
                    var errMsg = (response.body && response.body.error) || handleApiAuthError({ status: response.status }, response.body);
                    if (quotaFormError) {
                        quotaFormError.textContent = errMsg;
                        quotaFormError.style.display = "block";
                    }
                    return;
                }

                var updatedUser = response.body && response.body.data && response.body.data.user;
                closeQuotaModal();
                if (typeof act.onSuccess === "function") {
                    act.onSuccess(updatedUser);
                }
            })
            .catch(function (err) {
                isSubmittingQuota = false;
                if (quotaSubmitBtn) {
                    quotaSubmitBtn.disabled = false;
                    quotaSubmitBtn.textContent = "Save Quota";
                }
                if (quotaFormError) {
                    quotaFormError.textContent = err.message || "Network error. Failed to save quota.";
                    quotaFormError.style.display = "block";
                }
            });
        });
    }

    // =========================================================================
    // Permanent Account Deletion Modal Controller (Stage 9 FR9)
    // =========================================================================
    var deleteDialog = document.getElementById("admin-delete-user-dialog");
    var deleteSubtitle = deleteDialog ? deleteDialog.querySelector("[data-delete-dialog-subtitle]") : null;
    var deleteErrorAlert = deleteDialog ? deleteDialog.querySelector("[data-delete-error-alert]") : null;
    var deleteStep1 = deleteDialog ? deleteDialog.querySelector("[data-delete-step-1]") : null;
    var deleteStep2 = deleteDialog ? deleteDialog.querySelector("[data-delete-step-2]") : null;
    var deleteTargetUsername = deleteDialog ? deleteDialog.querySelector("[data-delete-target-username]") : null;
    var deleteTargetEmail = deleteDialog ? deleteDialog.querySelector("[data-delete-target-email]") : null;
    var deleteTargetRole = deleteDialog ? deleteDialog.querySelector("[data-delete-target-role]") : null;
    var deleteTargetUsed = deleteDialog ? deleteDialog.querySelector("[data-delete-target-used]") : null;
    var deleteExpectedUsername = deleteDialog ? deleteDialog.querySelector("[data-delete-expected-username]") : null;
    var deleteStep2Username = deleteDialog ? deleteDialog.querySelector("[data-delete-step2-username]") : null;
    var deleteUsernameInput = deleteDialog ? deleteDialog.querySelector("[data-delete-username-input]") : null;
    var deleteUsernameError = deleteDialog ? deleteDialog.querySelector("[data-delete-username-error]") : null;
    var deleteContinueBtn = deleteDialog ? deleteDialog.querySelector("[data-delete-continue-btn]") : null;
    var deleteFinalCheck = deleteDialog ? deleteDialog.querySelector("[data-delete-final-check]") : null;
    var deleteFinalError = deleteDialog ? deleteDialog.querySelector("[data-delete-final-error]") : null;
    var deleteBackBtn = deleteDialog ? deleteDialog.querySelector("[data-delete-back-btn]") : null;
    var deleteSubmitBtn = deleteDialog ? deleteDialog.querySelector("[data-delete-submit-btn]") : null;

    var pendingDeleteContext = null;
    var isDeletingAccount = false;

    function setDeleteBusy(busy) {
        isDeletingAccount = busy;
        if (deleteSubmitBtn) {
            deleteSubmitBtn.disabled = busy;
            deleteSubmitBtn.textContent = busy ? "Deleting..." : "Permanently Delete Account";
        }
        if (deleteBackBtn) deleteBackBtn.disabled = busy;
        if (deleteDialog) {
            deleteDialog.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
                btn.disabled = busy;
            });
        }
    }

    function showDeleteStep(stepNumber) {
        if (deleteStep1) deleteStep1.style.display = stepNumber === 1 ? "block" : "none";
        if (deleteStep2) deleteStep2.style.display = stepNumber === 2 ? "block" : "none";
    }

    function openDeleteModal(user, onCompleted) {
        if (!deleteDialog || !user) return;
        pendingDeleteContext = { user: user, onCompleted: onCompleted };
        setDeleteBusy(false);

        if (deleteSubtitle) deleteSubtitle.textContent = "Target account: " + (user.username || ("#" + user.id));
        if (deleteTargetUsername) deleteTargetUsername.textContent = user.username || "—";
        if (deleteTargetEmail) deleteTargetEmail.textContent = user.email || "—";
        if (deleteTargetRole) deleteTargetRole.textContent = user.role === "admin" ? "Administrator" : "Standard User";
        if (deleteTargetUsed) deleteTargetUsed.textContent = formatBytes(user.used_bytes || 0);
        if (deleteExpectedUsername) deleteExpectedUsername.textContent = user.username || "";
        if (deleteStep2Username) deleteStep2Username.textContent = user.username || "";

        if (deleteUsernameInput) deleteUsernameInput.value = "";
        if (deleteFinalCheck) deleteFinalCheck.checked = false;

        [deleteErrorAlert, deleteUsernameError, deleteFinalError].forEach(function (el) {
            if (el) {
                el.style.display = "none";
                el.textContent = "";
            }
        });

        showDeleteStep(1);

        if (typeof deleteDialog.showModal === "function") {
            deleteDialog.showModal();
        } else {
            deleteDialog.setAttribute("open", "true");
        }
        if (deleteUsernameInput) deleteUsernameInput.focus();
    }

    function closeDeleteModal() {
        if (isDeletingAccount) return;
        pendingDeleteContext = null;
        if (!deleteDialog) return;
        if (typeof deleteDialog.close === "function") {
            deleteDialog.close();
        } else {
            deleteDialog.removeAttribute("open");
        }
    }

    if (deleteDialog) {
        deleteDialog.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
            btn.addEventListener("click", closeDeleteModal);
        });
        deleteDialog.addEventListener("cancel", function (e) {
            if (isDeletingAccount) {
                e.preventDefault();
            } else {
                pendingDeleteContext = null;
            }
        });
    }

    if (deleteContinueBtn) {
        deleteContinueBtn.addEventListener("click", function () {
            if (!pendingDeleteContext || isDeletingAccount) return;
            if (deleteErrorAlert) deleteErrorAlert.style.display = "none";
            if (deleteUsernameError) {
                deleteUsernameError.style.display = "none";
                deleteUsernameError.textContent = "";
            }
            var typed = deleteUsernameInput ? deleteUsernameInput.value.trim() : "";
            var expected = pendingDeleteContext.user.username || "";
            if (!typed || typed !== expected) {
                if (deleteUsernameError) {
                    deleteUsernameError.textContent = "Please type '" + expected + "' exactly to continue.";
                    deleteUsernameError.style.display = "block";
                }
                if (deleteUsernameInput) deleteUsernameInput.focus();
                return;
            }
            showDeleteStep(2);
            if (deleteFinalCheck) deleteFinalCheck.focus();
        });
    }

    if (deleteBackBtn) {
        deleteBackBtn.addEventListener("click", function () {
            if (isDeletingAccount) return;
            if (deleteFinalError) deleteFinalError.style.display = "none";
            if (deleteErrorAlert) deleteErrorAlert.style.display = "none";
            showDeleteStep(1);
            if (deleteUsernameInput) deleteUsernameInput.focus();
        });
    }

    if (deleteSubmitBtn) {
        deleteSubmitBtn.addEventListener("click", function () {
            if (!pendingDeleteContext || isDeletingAccount) return;
            if (deleteErrorAlert) deleteErrorAlert.style.display = "none";
            if (deleteFinalError) {
                deleteFinalError.style.display = "none";
                deleteFinalError.textContent = "";
            }

            if (deleteFinalCheck && !deleteFinalCheck.checked) {
                if (deleteFinalError) {
                    deleteFinalError.textContent = "Please check the confirmation box before submitting permanent deletion.";
                    deleteFinalError.style.display = "block";
                }
                deleteFinalCheck.focus();
                return;
            }

            var ctx = pendingDeleteContext;
            setDeleteBusy(true);

            // Never silently retry a destructive deletion.
            fetch("/api/admin/users/" + encodeURIComponent(ctx.user.id), {
                method: "DELETE",
                headers: {
                    "Accept": "application/json",
                    "X-CSRF-Token": getCsrfToken()
                }
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    return { status: res.status, ok: res.ok, body: body };
                }).catch(function () {
                    return { status: res.status, ok: res.ok, body: null };
                });
            })
            .then(function (response) {
                setDeleteBusy(false);
                if (!response.ok || !response.body || response.body.success !== true) {
                    var errMsg = (response.body && response.body.error) || handleApiAuthError({ status: response.status }, response.body);
                    if (deleteErrorAlert) {
                        deleteErrorAlert.textContent = errMsg;
                        deleteErrorAlert.style.display = "block";
                    }
                    return;
                }

                closeDeleteModal();
                if (typeof ctx.onCompleted === "function") {
                    ctx.onCompleted(response.body, ctx.user);
                }
            })
            .catch(function (err) {
                setDeleteBusy(false);
                if (deleteErrorAlert) {
                    deleteErrorAlert.textContent = err.message || "Network error. Could not connect to the administration server.";
                    deleteErrorAlert.style.display = "block";
                }
            });
        });
    }

    // =========================================================================
    // 1. Admin Overview Controller
    // =========================================================================
    var overviewPage = document.querySelector("[data-admin-overview-page]");
    if (overviewPage) {
        var ovLoading = overviewPage.querySelector("[data-overview-loading]");
        var ovError = overviewPage.querySelector("[data-overview-error]");
        var ovErrorTitle = overviewPage.querySelector("[data-error-title]");
        var ovErrorMsg = overviewPage.querySelector("[data-error-message]");
        var ovContent = overviewPage.querySelector("[data-overview-content]");
        var ovRefreshBtn = overviewPage.querySelector("[data-refresh-overview]");
        var ovRetryBtn = overviewPage.querySelector("[data-overview-retry]");

        function loadOverview() {
            ovLoading.style.display = "block";
            ovError.style.display = "none";
            ovContent.style.display = "none";

            fetch("/api/admin/overview", {
                headers: { "Accept": "application/json" }
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    if (!res.ok) {
                        var msg = handleApiAuthError(res, body);
                        var err = new Error(msg);
                        err.status = res.status;
                        throw err;
                    }
                    return body;
                });
            })
            .then(function (response) {
                ovLoading.style.display = "none";
                var data = (response && response.data) || {};
                renderOverviewData(data);
                ovContent.style.display = "block";
            })
            .catch(function (err) {
                ovLoading.style.display = "none";
                ovError.style.display = "block";
                if (ovErrorTitle) {
                    ovErrorTitle.textContent = err.status === 403 ? "Access Denied" : "Unable to load dashboard data";
                }
                if (ovErrorMsg) {
                    ovErrorMsg.textContent = err.message || "An unexpected error occurred while fetching metrics.";
                }
            });
        }

        function renderOverviewData(data) {
            function setField(key, value) {
                var el = overviewPage.querySelector('[data-stat="' + key + '"]');
                if (el) {
                    el.textContent = (value !== undefined && value !== null) ? value : "0";
                }
            }

            var users = data.users || {};
            setField("users.total", users.total);
            setField("users.active", users.active);
            setField("users.disabled", users.disabled);
            setField("users.admins", users.admins);

            var files = data.files || {};
            setField("files.active", files.active);
            setField("files.deleted", files.deleted);
            setField("files.storage_used_bytes", formatBytes(files.storage_used_bytes || 0));

            var shares = data.shares || {};
            setField("shares.active", shares.active);
            setField("shares.expired", shares.expired);
            setField("shares.revoked", shares.revoked);
            setField("shares.unavailable", shares.unavailable);

            var backups = data.backups || {};
            setField("backups.total", backups.total);
            setField("backups.verified", backups.verified);
            setField("backups.damaged", backups.damaged);
            setField("backups.missing", backups.missing);

            var security = data.security || {};
            setField("security.recent_failed_logins", security.recent_failed_logins);
        }

        if (ovRefreshBtn) ovRefreshBtn.addEventListener("click", loadOverview);
        if (ovRetryBtn) ovRetryBtn.addEventListener("click", loadOverview);

        loadOverview();
    }

    // =========================================================================
    // 2. Admin User Directory Controller (with Management Controls)
    // =========================================================================
    var usersPage = document.querySelector("[data-admin-users-page]");
    if (usersPage) {
        var uLoading = usersPage.querySelector("[data-users-loading]");
        var uError = usersPage.querySelector("[data-users-error]");
        var uErrorTitle = usersPage.querySelector("[data-error-title]");
        var uErrorMsg = usersPage.querySelector("[data-error-message]");
        var uEmpty = usersPage.querySelector("[data-users-empty]");
        var uTableWrap = usersPage.querySelector("[data-users-table-wrap]");
        var uTbody = usersPage.querySelector("[data-users-tbody]");
        var uPaginationWrap = usersPage.querySelector("[data-users-pagination]");
        var uPaginationInfo = usersPage.querySelector("[data-pagination-info]");
        var uPaginationButtons = usersPage.querySelector("[data-pagination-buttons]");

        var filterForm = usersPage.querySelector("[data-users-filter-form]");
        var filterSearch = usersPage.querySelector("[data-filter-search]");
        var filterStatus = usersPage.querySelector("[data-filter-status]");
        var filterRole = usersPage.querySelector("[data-filter-role]");
        var filterResetBtn = usersPage.querySelector("[data-filter-reset]");
        var filterResetEmptyBtn = usersPage.querySelector("[data-filter-reset-empty]");
        var refreshUsersBtn = usersPage.querySelector("[data-refresh-users]");
        var usersRetryBtn = usersPage.querySelector("[data-users-retry]");

        // Detail dialog references
        var detailDialog = document.getElementById("admin-user-detail-dialog");
        var dialogLoading = detailDialog ? detailDialog.querySelector("[data-dialog-loading]") : null;
        var dialogError = detailDialog ? detailDialog.querySelector("[data-dialog-error]") : null;
        var dialogErrorMsg = detailDialog ? detailDialog.querySelector("[data-dialog-error-msg]") : null;
        var dialogBody = detailDialog ? detailDialog.querySelector("[data-dialog-body]") : null;
        var dialogSuccess = detailDialog ? detailDialog.querySelector("[data-dialog-success]") : null;
        var dialogSuccessText = detailDialog ? detailDialog.querySelector("[data-dialog-success-text]") : null;

        var dialogToggleStatusBtn = detailDialog ? detailDialog.querySelector("[data-dialog-toggle-status-btn]") : null;
        var dialogStatusDesc = detailDialog ? detailDialog.querySelector("[data-dialog-status-desc]") : null;
        var dialogToggleRoleBtn = detailDialog ? detailDialog.querySelector("[data-dialog-toggle-role-btn]") : null;
        var dialogRoleDesc = detailDialog ? detailDialog.querySelector("[data-dialog-role-desc]") : null;
        var dialogEditQuotaBtn = detailDialog ? detailDialog.querySelector("[data-dialog-edit-quota-btn]") : null;
        var dialogDeleteCard = detailDialog ? detailDialog.querySelector("[data-dialog-delete-card]") : null;
        var dialogDeleteBtn = detailDialog ? detailDialog.querySelector("[data-dialog-delete-btn]") : null;
        var dialogFullpageLink = detailDialog ? detailDialog.querySelector("[data-dialog-fullpage-link]") : null;

        var currentAdminId = getCurrentAdminId(usersPage);
        var activeUserDetailRequestId = 0;
        var activeDetailedUser = null;

        var successBanner = usersPage.querySelector("[data-admin-success-banner]");
        var successText = usersPage.querySelector("[data-admin-success-text]");
        var alertCloseBtn = usersPage.querySelector("[data-alert-close]");

        var currentPage = 1;
        var perPage = 20;

        function showSuccessBanner(message, variant) {
            showAlertBanner(successBanner, successText, message, variant || "success");
        }

        try {
            var storedNotice = window.sessionStorage.getItem(DELETE_NOTICE_KEY);
            if (storedNotice) {
                window.sessionStorage.removeItem(DELETE_NOTICE_KEY);
                var parsedNotice = JSON.parse(storedNotice);
                if (parsedNotice && parsedNotice.message) {
                    showSuccessBanner(parsedNotice.message, parsedNotice.variant || "success");
                }
            }
        } catch (e) {}

        if (alertCloseBtn) {
            alertCloseBtn.addEventListener("click", function () {
                if (successBanner) successBanner.style.display = "none";
            });
        }

        function loadUsers(page) {
            if (page) currentPage = page;

            uLoading.style.display = "block";
            uError.style.display = "none";
            uEmpty.style.display = "none";
            uTableWrap.style.display = "none";

            var params = new URLSearchParams();
            params.set("page", currentPage);
            params.set("per_page", perPage);

            var querySearch = filterSearch ? filterSearch.value.trim() : "";
            var queryStatus = filterStatus ? filterStatus.value : "";
            var queryRole = filterRole ? filterRole.value : "";

            if (querySearch) params.set("search", querySearch);
            if (queryStatus) params.set("status", queryStatus);
            if (queryRole) params.set("role", queryRole);

            fetch("/api/admin/users?" + params.toString(), {
                headers: { "Accept": "application/json" }
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    if (!res.ok) {
                        var msg = handleApiAuthError(res, body);
                        var err = new Error(msg);
                        err.status = res.status;
                        throw err;
                    }
                    return body;
                });
            })
            .then(function (response) {
                uLoading.style.display = "none";
                var data = response.data || {};
                var users = data.users || [];
                var pagination = data.pagination || { page: 1, per_page: perPage, total: users.length, pages: 1 };

                if (users.length === 0) {
                    uEmpty.style.display = "block";
                    return;
                }

                renderUsersTable(users);
                renderPagination(pagination);
                uTableWrap.style.display = "block";
            })
            .catch(function (err) {
                uLoading.style.display = "none";
                uError.style.display = "block";
                if (uErrorTitle) {
                    uErrorTitle.textContent = err.status === 403 ? "Access Denied" : "Unable to load user directory";
                }
                if (uErrorMsg) {
                    uErrorMsg.textContent = err.message || "An error occurred while fetching users.";
                }
            });
        }

        function promptToggleStatus(user, onSuccess) {
            var isActive = (user.is_active === true || user.is_active === 1);
            var newStatus = !isActive;
            var actionVerb = newStatus ? "Enable" : "Disable";

            openConfirmModal({
                userId: user.id,
                payload: { is_active: newStatus },
                title: actionVerb + " Account: " + (user.username || ("#" + user.id)),
                description: newStatus
                    ? "Are you sure you want to re-enable access for '" + user.username + "'? The user will be able to log in and access their files."
                    : "Are you sure you want to disable '" + user.username + "'?",
                warning: newStatus
                    ? null
                    : "Disabling this account will immediately revoke all active sessions and block the user from logging in until re-enabled by an administrator.",
                warningHeading: "Security Impact:",
                buttonText: actionVerb + " Account",
                buttonClass: newStatus ? "btn-primary" : "btn-danger",
                onSuccess: function (updatedUser) {
                    showSuccessBanner("Account '" + (updatedUser.username || user.username) + "' was successfully " + (newStatus ? "enabled." : "disabled."));
                    loadUsers(currentPage);
                    if (typeof onSuccess === "function") onSuccess(updatedUser);
                }
            });
        }

        function promptToggleRole(user, onSuccess) {
            var isCurrentlyAdmin = user.role === "admin";
            var newRole = isCurrentlyAdmin ? "user" : "admin";
            var actionTitle = isCurrentlyAdmin ? "Demote to Standard User" : "Promote to Administrator";

            openConfirmModal({
                userId: user.id,
                payload: { role: newRole },
                title: actionTitle + ": " + (user.username || ("#" + user.id)),
                description: isCurrentlyAdmin
                    ? "Are you sure you want to revoke administrator privileges from '" + user.username + "'?"
                    : "Are you sure you want to grant full administrator privileges to '" + user.username + "'?",
                warning: isCurrentlyAdmin
                    ? "This user will lose access to the administration dashboard, user directory, system metrics, and administrative controls."
                    : "Administrators have full visibility into system metrics, all registered accounts, storage allocations, and administrative controls.",
                warningHeading: "Privilege Notice:",
                buttonText: isCurrentlyAdmin ? "Revoke Admin Role" : "Grant Admin Role",
                buttonClass: isCurrentlyAdmin ? "btn-danger" : "btn-primary",
                onSuccess: function (updatedUser) {
                    showSuccessBanner("Role for '" + (updatedUser.username || user.username) + "' updated to " + (newRole === "admin" ? "Administrator." : "Standard User."));
                    loadUsers(currentPage);
                    if (typeof onSuccess === "function") onSuccess(updatedUser);
                }
            });
        }

        function promptEditQuota(user, onSuccess) {
            openQuotaModal(user, function (updatedUser) {
                var quotaDesc = updatedUser.quota_bytes > 0 ? formatBytes(updatedUser.quota_bytes) : "Default";
                showSuccessBanner("Storage quota for '" + (updatedUser.username || user.username) + "' updated to " + quotaDesc + ".");
                loadUsers(currentPage);
                if (typeof onSuccess === "function") onSuccess(updatedUser);
            });
        }

        function renderUsersTable(users) {
            uTbody.innerHTML = "";

            users.forEach(function (user) {
                var tr = document.createElement("tr");

                // Username
                var tdUser = document.createElement("td");
                tdUser.setAttribute("data-label", "Username");
                var strong = document.createElement("strong");
                strong.textContent = user.username || "—";
                tdUser.appendChild(strong);

                // Email
                var tdEmail = document.createElement("td");
                tdEmail.setAttribute("data-label", "Email");
                tdEmail.textContent = user.email || "—";

                // Role
                var tdRole = document.createElement("td");
                tdRole.setAttribute("data-label", "Role");
                tdRole.appendChild(renderRoleBadge(user.role));

                // Status
                var tdStatus = document.createElement("td");
                tdStatus.setAttribute("data-label", "Status");
                tdStatus.appendChild(renderStatusBadge(user.is_active));

                // Quota
                var tdQuota = document.createElement("td");
                tdQuota.setAttribute("data-label", "Quota");
                tdQuota.className = "col-meta";
                var quotaBytes = user.effective_quota_bytes || user.quota_bytes || 0;
                tdQuota.textContent = quotaBytes > 0 ? formatBytes(quotaBytes) : "Default";

                // Used Storage
                var tdUsed = document.createElement("td");
                tdUsed.setAttribute("data-label", "Used Storage");
                tdUsed.className = "col-meta";
                tdUsed.textContent = formatBytes(user.used_bytes || 0);

                // Registered
                var tdCreated = document.createElement("td");
                tdCreated.setAttribute("data-label", "Registered");
                tdCreated.className = "col-meta";
                tdCreated.textContent = formatDate(user.created_at);

                // Actions cell with Quick Management Controls
                var tdActions = document.createElement("td");
                tdActions.setAttribute("data-label", "Actions");
                var actionsWrap = document.createElement("div");
                actionsWrap.className = "table-actions-cell";

                // 1. Inspect Details Button
                var inspectBtn = document.createElement("button");
                inspectBtn.type = "button";
                inspectBtn.className = "btn btn-secondary btn-sm";
                inspectBtn.textContent = "Details";
                inspectBtn.setAttribute("aria-label", "View details and controls for " + user.username);
                inspectBtn.addEventListener("click", function () {
                    openUserDetailDialog(user.id);
                });
                actionsWrap.appendChild(inspectBtn);

                // 2. Toggle Status Quick Button
                var isActive = (user.is_active === true || user.is_active === 1);
                var statusBtn = document.createElement("button");
                statusBtn.type = "button";
                statusBtn.className = "btn btn-sm " + (isActive ? "btn-secondary" : "btn-primary");
                statusBtn.textContent = isActive ? "Disable" : "Enable";
                statusBtn.setAttribute("aria-label", (isActive ? "Disable " : "Enable ") + user.username);
                statusBtn.addEventListener("click", function () {
                    promptToggleStatus(user);
                });
                actionsWrap.appendChild(statusBtn);

                // 3. Edit Quota Quick Button
                var quotaBtn = document.createElement("button");
                quotaBtn.type = "button";
                quotaBtn.className = "btn btn-secondary btn-sm";
                quotaBtn.textContent = "Quota";
                quotaBtn.setAttribute("aria-label", "Modify storage quota for " + user.username);
                quotaBtn.addEventListener("click", function () {
                    promptEditQuota(user);
                });
                actionsWrap.appendChild(quotaBtn);

                tdActions.appendChild(actionsWrap);

                tr.appendChild(tdUser);
                tr.appendChild(tdEmail);
                tr.appendChild(tdRole);
                tr.appendChild(tdStatus);
                tr.appendChild(tdQuota);
                tr.appendChild(tdUsed);
                tr.appendChild(tdCreated);
                tr.appendChild(tdActions);

                uTbody.appendChild(tr);
            });
        }

        function renderPagination(p) {
            if (!uPaginationWrap || !uPaginationButtons) return;

            var total = p.total || 0;
            var pages = p.pages || 1;
            var current = p.page || 1;

            if (total === 0) {
                uPaginationWrap.style.display = "none";
                return;
            }

            uPaginationWrap.style.display = "flex";
            var start = ((current - 1) * p.per_page) + 1;
            var end = Math.min(total, current * p.per_page);
            uPaginationInfo.textContent = "Showing " + start + "–" + end + " of " + total + " accounts";

            uPaginationButtons.innerHTML = "";

            var prevBtn = document.createElement("button");
            prevBtn.type = "button";
            prevBtn.textContent = "← Previous";
            prevBtn.disabled = current <= 1;
            prevBtn.addEventListener("click", function () {
                if (current > 1) loadUsers(current - 1);
            });
            uPaginationButtons.appendChild(prevBtn);

            for (var i = 1; i <= pages; i++) {
                if (i === 1 || i === pages || (i >= current - 2 && i <= current + 2)) {
                    var pageBtn = document.createElement("button");
                    pageBtn.type = "button";
                    pageBtn.textContent = String(i);
                    if (i === current) {
                        pageBtn.className = "active-page";
                        pageBtn.setAttribute("aria-current", "page");
                    }
                    (function (targetPage) {
                        pageBtn.addEventListener("click", function () {
                            if (targetPage !== current) loadUsers(targetPage);
                        });
                    })(i);
                    uPaginationButtons.appendChild(pageBtn);
                } else if (i === current - 3 || i === current + 3) {
                    var dots = document.createElement("span");
                    dots.className = "muted";
                    dots.textContent = "…";
                    dots.style.padding = "0 0.25rem";
                    uPaginationButtons.appendChild(dots);
                }
            }

            var nextBtn = document.createElement("button");
            nextBtn.type = "button";
            nextBtn.textContent = "Next →";
            nextBtn.disabled = current >= pages;
            nextBtn.addEventListener("click", function () {
                if (current < pages) loadUsers(current + 1);
            });
            uPaginationButtons.appendChild(nextBtn);
        }

        function openUserDetailDialog(userId) {
            if (!detailDialog) return;

            activeUserDetailRequestId++;
            var requestId = activeUserDetailRequestId;

            dialogLoading.style.display = "block";
            dialogError.style.display = "none";
            dialogBody.style.display = "none";
            if (dialogSuccess) dialogSuccess.style.display = "none";

            var subtitle = detailDialog.querySelector("[data-detail-subtitle]");
            if (subtitle) subtitle.textContent = "User ID: " + userId;

            if (typeof detailDialog.showModal === "function") {
                detailDialog.showModal();
            } else {
                detailDialog.setAttribute("open", "true");
            }

            fetch("/api/admin/users/" + encodeURIComponent(userId), {
                headers: { "Accept": "application/json" }
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    if (!res.ok) {
                        var msg = handleApiAuthError(res, body);
                        throw new Error(msg);
                    }
                    return body;
                });
            })
            .then(function (response) {
                if (requestId !== activeUserDetailRequestId) return;
                dialogLoading.style.display = "none";
                var user = response.data && (response.data.user || response.data);
                if (!user) throw new Error("No user profile returned from API.");

                activeDetailedUser = user;
                populateUserDetailFields(detailDialog, user);
                dialogBody.style.display = "block";
            })
            .catch(function (err) {
                if (requestId !== activeUserDetailRequestId) return;
                dialogLoading.style.display = "none";
                dialogError.style.display = "block";
                if (dialogErrorMsg) dialogErrorMsg.textContent = err.message || "Failed to load account details.";
            });
        }

        function populateUserDetailFields(root, user) {
            function setText(sel, val) {
                var el = root.querySelector(sel);
                if (el) el.textContent = val || "—";
            }

            setText("[data-detail-username]", user.username);
            setText("[data-detail-email]", user.email);

            var roleEl = root.querySelector("[data-detail-role]");
            if (roleEl) {
                roleEl.innerHTML = "";
                roleEl.appendChild(renderRoleBadge(user.role));
            }

            var statusEl = root.querySelector("[data-detail-status]");
            if (statusEl) {
                statusEl.innerHTML = "";
                statusEl.appendChild(renderStatusBadge(user.is_active));
            }

            setText("[data-detail-created]", formatDate(user.created_at));

            // Storage Visualization
            var used = user.used_bytes || 0;
            var quota = user.effective_quota_bytes || user.quota_bytes || 0;
            var percent = quota > 0 ? Math.min(100, Math.round((used / quota) * 100)) : (used > 0 ? 100 : 0);

            var fillEl = root.querySelector("[data-detail-storage-fill]");
            if (fillEl) {
                fillEl.style.width = percent + "%";
                fillEl.className = "user-storage-fill" + (percent > 90 ? " fill-danger" : (percent > 75 ? " fill-warn" : ""));
            }

            setText("[data-detail-storage-used]", "Used: " + formatBytes(used) + " (" + percent + "%)");
            setText("[data-detail-storage-quota]", "Quota: " + (quota > 0 ? formatBytes(quota) : "No quota"));

            // Dynamic Labels for Actions
            var isActive = (user.is_active === true || user.is_active === 1);
            if (dialogToggleStatusBtn) {
                dialogToggleStatusBtn.textContent = isActive ? "Disable Account" : "Enable Account";
                dialogToggleStatusBtn.className = "btn btn-sm " + (isActive ? "btn-danger" : "btn-primary");
            }
            if (dialogStatusDesc) {
                dialogStatusDesc.textContent = isActive
                    ? "Currently active. Disabling will prevent sign-in."
                    : "Currently disabled. Enabling will restore sign-in access.";
            }

            var isAdmin = user.role === "admin";
            if (dialogToggleRoleBtn) {
                dialogToggleRoleBtn.textContent = isAdmin ? "Demote to User" : "Promote to Admin";
                dialogToggleRoleBtn.className = "btn btn-sm " + (isAdmin ? "btn-danger" : "btn-primary");
            }
            if (dialogRoleDesc) {
                dialogRoleDesc.textContent = isAdmin
                    ? "Currently an administrator with full permissions."
                    : "Currently a standard user account.";
            }

            if (dialogFullpageLink) {
                dialogFullpageLink.href = "/admin/users/" + encodeURIComponent(user.id);
            }

            var isSelf = currentAdminId !== null && Number(user.id) === currentAdminId;
            if (dialogDeleteCard) {
                dialogDeleteCard.style.display = isSelf ? "none" : "flex";
            }
            if (dialogDeleteBtn) {
                dialogDeleteBtn.disabled = isSelf;
            }
        }

        // Attach modal action triggers
        if (dialogToggleStatusBtn) {
            dialogToggleStatusBtn.addEventListener("click", function () {
                if (!activeDetailedUser) return;
                promptToggleStatus(activeDetailedUser, function (updatedUser) {
                    activeDetailedUser = updatedUser;
                    populateUserDetailFields(detailDialog, updatedUser);
                    if (dialogSuccess && dialogSuccessText) {
                        dialogSuccessText.textContent = "Account status successfully updated.";
                        dialogSuccess.style.display = "flex";
                    }
                });
            });
        }

        if (dialogToggleRoleBtn) {
            dialogToggleRoleBtn.addEventListener("click", function () {
                if (!activeDetailedUser) return;
                promptToggleRole(activeDetailedUser, function (updatedUser) {
                    activeDetailedUser = updatedUser;
                    populateUserDetailFields(detailDialog, updatedUser);
                    if (dialogSuccess && dialogSuccessText) {
                        dialogSuccessText.textContent = "Account role successfully updated.";
                        dialogSuccess.style.display = "flex";
                    }
                });
            });
        }

        if (dialogEditQuotaBtn) {
            dialogEditQuotaBtn.addEventListener("click", function () {
                if (!activeDetailedUser) return;
                promptEditQuota(activeDetailedUser, function (updatedUser) {
                    activeDetailedUser = updatedUser;
                    populateUserDetailFields(detailDialog, updatedUser);
                    if (dialogSuccess && dialogSuccessText) {
                        dialogSuccessText.textContent = "Storage quota successfully updated.";
                        dialogSuccess.style.display = "flex";
                    }
                });
            });
        }

        if (dialogDeleteBtn) {
            dialogDeleteBtn.addEventListener("click", function () {
                if (!activeDetailedUser) return;
                if (currentAdminId !== null && Number(activeDetailedUser.id) === currentAdminId) return;
                openDeleteModal(activeDetailedUser, function (body, targetUser) {
                    if (detailDialog) {
                        if (typeof detailDialog.close === "function") {
                            detailDialog.close();
                        } else {
                            detailDialog.removeAttribute("open");
                        }
                    }
                    activeDetailedUser = null;
                    var outcome = formatDeletionOutcome(body, targetUser && targetUser.username);
                    showSuccessBanner(outcome.message, outcome.variant);
                    loadUsers(1);
                });
            });
        }

        // Detail dialog close buttons
        detailDialog.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                if (typeof detailDialog.close === "function") {
                    detailDialog.close();
                } else {
                    detailDialog.removeAttribute("open");
                }
            });
        });

        // =====================================================================
        // Create User Modal & Form Handling
        // =====================================================================
        var createDialog = document.getElementById("admin-create-user-dialog");
        var openCreateBtn = usersPage.querySelector("[data-open-create-user]");
        var createForm = createDialog ? createDialog.querySelector("[data-create-user-form]") : null;
        var createAlert = createDialog ? createDialog.querySelector("[data-create-error-alert]") : null;
        var createSubmitBtn = createDialog ? createDialog.querySelector("[data-create-submit-btn]") : null;

        var fieldUsername = createForm ? createForm.querySelector("[data-field-username]") : null;
        var fieldEmail = createForm ? createForm.querySelector("[data-field-email]") : null;
        var fieldPassword = createForm ? createForm.querySelector("[data-field-password]") : null;
        var fieldConfirmPassword = createForm ? createForm.querySelector("[data-field-confirm-password]") : null;
        var fieldQuota = createForm ? createForm.querySelector("[data-field-quota]") : null;

        var errUsername = createForm ? createForm.querySelector("[data-error-username]") : null;
        var errEmail = createForm ? createForm.querySelector("[data-error-email]") : null;
        var errPassword = createForm ? createForm.querySelector("[data-error-password]") : null;
        var errConfirmPassword = createForm ? createForm.querySelector("[data-error-confirm-password]") : null;
        var errQuota = createForm ? createForm.querySelector("[data-error-quota]") : null;

        var isSubmittingUser = false;

        function clearCreateErrors() {
            if (createAlert) {
                createAlert.style.display = "none";
                createAlert.textContent = "";
            }
            [errUsername, errEmail, errPassword, errConfirmPassword, errQuota].forEach(function (el) {
                if (el) {
                    el.style.display = "none";
                    el.textContent = "";
                }
            });
        }

        function setFieldError(errEl, message) {
            if (errEl) {
                errEl.textContent = message;
                errEl.style.display = "block";
            }
        }

        function setFormAlert(message) {
            if (createAlert) {
                createAlert.textContent = message;
                createAlert.style.display = "block";
            }
        }

        function openCreateUserModal() {
            if (!createDialog) return;
            clearCreateErrors();
            if (createForm) createForm.reset();

            if (typeof createDialog.showModal === "function") {
                createDialog.showModal();
            } else {
                createDialog.setAttribute("open", "true");
            }
            if (fieldUsername) fieldUsername.focus();
        }

        function closeCreateUserModal() {
            if (!createDialog) return;
            if (typeof createDialog.close === "function") {
                createDialog.close();
            } else {
                createDialog.removeAttribute("open");
            }
        }

        if (openCreateBtn) {
            openCreateBtn.addEventListener("click", openCreateUserModal);
        }

        if (createDialog) {
            createDialog.querySelectorAll("[data-dialog-close]").forEach(function (btn) {
                btn.addEventListener("click", closeCreateUserModal);
            });
        }

        var USERNAME_REGEX = /^[A-Za-z0-9_.-]{3,50}$/;
        var EMAIL_REGEX = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

        if (createForm) {
            createForm.addEventListener("submit", function (e) {
                e.preventDefault();
                if (isSubmittingUser) return;

                clearCreateErrors();

                var rawUsername = fieldUsername ? fieldUsername.value.trim() : "";
                var rawEmail = fieldEmail ? fieldEmail.value.trim() : "";
                var rawPassword = fieldPassword ? fieldPassword.value : "";
                var rawConfirmPassword = fieldConfirmPassword ? fieldConfirmPassword.value : "";
                var rawQuota = fieldQuota ? fieldQuota.value.trim() : "";

                var hasError = false;

                if (!rawUsername) {
                    setFieldError(errUsername, "Username is required.");
                    hasError = true;
                } else if (!USERNAME_REGEX.test(rawUsername)) {
                    setFieldError(errUsername, "Username must be 3–50 characters (letters, numbers, dots, dashes, underscores).");
                    hasError = true;
                }

                if (!rawEmail) {
                    setFieldError(errEmail, "Email address is required.");
                    hasError = true;
                } else if (!EMAIL_REGEX.test(rawEmail) || rawEmail.length > 255) {
                    setFieldError(errEmail, "Enter a valid email address.");
                    hasError = true;
                }

                if (!rawPassword) {
                    setFieldError(errPassword, "Password is required.");
                    hasError = true;
                } else if (rawPassword.length < 8) {
                    setFieldError(errPassword, "Password must be at least 8 characters long.");
                    hasError = true;
                } else if (rawPassword.length > 128) {
                    setFieldError(errPassword, "Password cannot exceed 128 characters.");
                    hasError = true;
                }

                if (!rawConfirmPassword) {
                    setFieldError(errConfirmPassword, "Please confirm the password.");
                    hasError = true;
                } else if (rawPassword !== rawConfirmPassword) {
                    setFieldError(errConfirmPassword, "Passwords do not match.");
                    hasError = true;
                }

                var parsedQuota = 0;
                if (rawQuota !== "") {
                    if (!/^\d+$/.test(rawQuota)) {
                        setFieldError(errQuota, "Quota must be a non-negative whole integer measured in bytes.");
                        hasError = true;
                    } else {
                        var quotaNum = Number(rawQuota);
                        if (!Number.isSafeInteger(quotaNum) || quotaNum < 0) {
                            setFieldError(errQuota, "Quota value is out of safe range.");
                            hasError = true;
                        } else {
                            parsedQuota = quotaNum;
                        }
                    }
                }

                if (hasError) return;

                isSubmittingUser = true;
                if (createSubmitBtn) {
                    createSubmitBtn.disabled = true;
                    createSubmitBtn.textContent = "Creating...";
                }

                fetch("/api/admin/users", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "X-CSRF-Token": getCsrfToken()
                    },
                    body: JSON.stringify({
                        username: rawUsername,
                        email: rawEmail,
                        password: rawPassword,
                        quota_bytes: parsedQuota
                    })
                })
                .then(function (res) {
                    return res.json().then(function (body) {
                        return { status: res.status, ok: res.ok, body: body };
                    }).catch(function () {
                        return { status: res.status, ok: res.ok, body: null };
                    });
                })
                .then(function (response) {
                    isSubmittingUser = false;
                    if (createSubmitBtn) {
                        createSubmitBtn.disabled = false;
                        createSubmitBtn.textContent = "Create Account";
                    }

                    if (!response.ok) {
                        var status = response.status;
                        var errBody = response.body;
                        var errorMsg = (errBody && errBody.error) || "";

                        if (status === 400) {
                            setFormAlert(errorMsg || "Invalid input or missing required fields.");
                        } else if (status === 401) {
                            setFormAlert("Authentication required. Please log in as an administrator.");
                        } else if (status === 403) {
                            setFormAlert("Administrator access required to perform this action.");
                        } else if (status === 409) {
                            setFormAlert(errorMsg || "That username or email address is already registered.");
                        } else if (status === 500) {
                            setFormAlert(errorMsg || "Unable to create the user account due to a server error. Please try again.");
                        } else {
                            setFormAlert(errorMsg || ("Failed to create account (HTTP " + status + ")."));
                        }
                        return;
                    }

                    closeCreateUserModal();
                    createForm.reset();

                    var createdUser = response.body && response.body.data && response.body.data.user;
                    var createdName = (createdUser && createdUser.username) || rawUsername;
                    showSuccessBanner("User account '" + createdName + "' created successfully.");

                    loadUsers(currentPage);
                })
                .catch(function (err) {
                    isSubmittingUser = false;
                    if (createSubmitBtn) {
                        createSubmitBtn.disabled = false;
                        createSubmitBtn.textContent = "Create Account";
                    }
                    setFormAlert(err.message || "Network error. Could not connect to the administration server.");
                });
            });
        }

        // Filter Form Submissions
        if (filterForm) {
            filterForm.addEventListener("submit", function (e) {
                e.preventDefault();
                loadUsers(1);
            });
        }

        function resetFilters() {
            if (filterSearch) filterSearch.value = "";
            if (filterStatus) filterStatus.value = "";
            if (filterRole) filterRole.value = "";
            loadUsers(1);
        }

        if (filterResetBtn) filterResetBtn.addEventListener("click", resetFilters);
        if (filterResetEmptyBtn) filterResetEmptyBtn.addEventListener("click", resetFilters);
        if (refreshUsersBtn) refreshUsersBtn.addEventListener("click", function () { loadUsers(); });
        if (usersRetryBtn) usersRetryBtn.addEventListener("click", function () { loadUsers(); });

        loadUsers(1);
    }

    // =========================================================================
    // 3. Admin Standalone User Detail Page Controller (with Management Controls)
    // =========================================================================
    var userDetailPage = document.querySelector("[data-admin-user-detail-page]");
    if (userDetailPage) {
        var dpLoading = userDetailPage.querySelector("[data-detail-page-loading]");
        var dpError = userDetailPage.querySelector("[data-detail-page-error]");
        var dpErrorTitle = userDetailPage.querySelector("[data-error-title]");
        var dpErrorMsg = userDetailPage.querySelector("[data-error-message]");
        var dpContent = userDetailPage.querySelector("[data-detail-page-content]");
        var dpRefreshBtn = userDetailPage.querySelector("[data-refresh-detail]");

        var dpSuccessBanner = userDetailPage.querySelector("[data-admin-success-banner]");
        var dpSuccessText = userDetailPage.querySelector("[data-admin-success-text]");
        var dpAlertCloseBtn = userDetailPage.querySelector("[data-alert-close]");

        var dpToggleStatusBtn = userDetailPage.querySelector("[data-page-toggle-status-btn]");
        var dpStatusDesc = userDetailPage.querySelector("[data-page-status-desc]");
        var dpToggleRoleBtn = userDetailPage.querySelector("[data-page-toggle-role-btn]");
        var dpRoleDesc = userDetailPage.querySelector("[data-page-role-desc]");
        var dpEditQuotaBtn = userDetailPage.querySelector("[data-page-edit-quota-btn]");
        var dpDeleteCard = userDetailPage.querySelector("[data-page-delete-card]");
        var dpDeleteBtn = userDetailPage.querySelector("[data-page-delete-btn]");

        var dpCurrentAdminId = getCurrentAdminId(userDetailPage);
        var currentStandaloneUser = null;

        function showDetailSuccessBanner(message, variant) {
            showAlertBanner(dpSuccessBanner, dpSuccessText, message, variant || "success");
        }

        if (dpAlertCloseBtn) {
            dpAlertCloseBtn.addEventListener("click", function () {
                if (dpSuccessBanner) dpSuccessBanner.style.display = "none";
            });
        }

        var pathSegments = window.location.pathname.split("/").filter(Boolean);
        var userId = pathSegments[pathSegments.length - 1];

        function loadStandaloneUserDetail() {
            if (!userId || isNaN(Number(userId))) {
                dpLoading.style.display = "none";
                dpError.style.display = "block";
                if (dpErrorTitle) dpErrorTitle.textContent = "Invalid User Specified";
                if (dpErrorMsg) dpErrorMsg.textContent = "No valid user ID was provided in the route URL.";
                return;
            }

            dpLoading.style.display = "block";
            dpError.style.display = "none";
            dpContent.style.display = "none";

            fetch("/api/admin/users/" + encodeURIComponent(userId), {
                headers: { "Accept": "application/json" }
            })
            .then(function (res) {
                return res.json().then(function (body) {
                    if (!res.ok) {
                        var msg = handleApiAuthError(res, body);
                        var err = new Error(msg);
                        err.status = res.status;
                        throw err;
                    }
                    return body;
                });
            })
            .then(function (response) {
                dpLoading.style.display = "none";
                var user = response.data && (response.data.user || response.data);
                if (!user) throw new Error("No user profile returned from API.");

                currentStandaloneUser = user;
                renderStandaloneUserDetail(user);
                dpContent.style.display = "block";
            })
            .catch(function (err) {
                dpLoading.style.display = "none";
                dpError.style.display = "block";
                if (dpErrorTitle) {
                    dpErrorTitle.textContent = err.status === 403 ? "Access Denied" : "User Not Found";
                }
                if (dpErrorMsg) {
                    dpErrorMsg.textContent = err.message || "Failed to load account information.";
                }
            });
        }

        function renderStandaloneUserDetail(user) {
            function setText(sel, val) {
                var el = userDetailPage.querySelector(sel);
                if (el) el.textContent = val || "—";
            }

            setText("[data-page-user-heading]", "Account Profile: " + (user.username || "User"));
            setText("[data-page-user-id]", user.id);
            setText("[data-page-user-username]", user.username);
            setText("[data-page-user-email]", user.email);

            var roleEl = userDetailPage.querySelector("[data-page-user-role]");
            if (roleEl) {
                roleEl.innerHTML = "";
                roleEl.appendChild(renderRoleBadge(user.role));
            }

            var statusEl = userDetailPage.querySelector("[data-page-user-status]");
            if (statusEl) {
                statusEl.innerHTML = "";
                statusEl.appendChild(renderStatusBadge(user.is_active));
            }

            setText("[data-page-user-created]", formatDate(user.created_at));

            var used = user.used_bytes || 0;
            var quota = user.effective_quota_bytes || user.quota_bytes || 0;
            var percent = quota > 0 ? Math.min(100, Math.round((used / quota) * 100)) : (used > 0 ? 100 : 0);

            var fillEl = userDetailPage.querySelector("[data-page-user-storage-fill]");
            if (fillEl) {
                fillEl.style.width = percent + "%";
                fillEl.className = "user-storage-fill" + (percent > 90 ? " fill-danger" : (percent > 75 ? " fill-warn" : ""));
            }

            setText("[data-page-user-storage-used]", "Used: " + formatBytes(used) + " (" + percent + "%)");
            setText("[data-page-user-storage-quota]", "Quota: " + (quota > 0 ? formatBytes(quota) : "No quota"));

            // Dynamic Action Button State
            var isActive = (user.is_active === true || user.is_active === 1);
            if (dpToggleStatusBtn) {
                dpToggleStatusBtn.textContent = isActive ? "Disable Account" : "Enable Account";
                dpToggleStatusBtn.className = "btn btn-sm " + (isActive ? "btn-danger" : "btn-primary");
            }
            if (dpStatusDesc) {
                dpStatusDesc.textContent = isActive
                    ? "Currently active. Disabling will prevent sign-in."
                    : "Currently disabled. Enabling will restore sign-in access.";
            }

            var isAdmin = user.role === "admin";
            if (dpToggleRoleBtn) {
                dpToggleRoleBtn.textContent = isAdmin ? "Demote to User" : "Promote to Admin";
                dpToggleRoleBtn.className = "btn btn-sm " + (isAdmin ? "btn-danger" : "btn-primary");
            }
            if (dpRoleDesc) {
                dpRoleDesc.textContent = isAdmin
                    ? "Currently an administrator with full permissions."
                    : "Currently a standard user account.";
            }

            var isSelf = dpCurrentAdminId !== null && Number(user.id) === dpCurrentAdminId;
            if (dpDeleteCard) {
                dpDeleteCard.style.display = isSelf ? "none" : "flex";
            }
            if (dpDeleteBtn) {
                dpDeleteBtn.disabled = isSelf;
            }
        }

        // Action Handlers for Standalone Page
        if (dpToggleStatusBtn) {
            dpToggleStatusBtn.addEventListener("click", function () {
                if (!currentStandaloneUser) return;
                var user = currentStandaloneUser;
                var isActive = (user.is_active === true || user.is_active === 1);
                var newStatus = !isActive;
                var actionVerb = newStatus ? "Enable" : "Disable";

                openConfirmModal({
                    userId: user.id,
                    payload: { is_active: newStatus },
                    title: actionVerb + " Account: " + (user.username || ("#" + user.id)),
                    description: newStatus
                        ? "Are you sure you want to re-enable access for '" + user.username + "'? The user will be able to log in and access their files."
                        : "Are you sure you want to disable '" + user.username + "'?",
                    warning: newStatus
                        ? null
                        : "Disabling this account will immediately revoke all active sessions and block the user from logging in until re-enabled by an administrator.",
                    warningHeading: "Security Impact:",
                    buttonText: actionVerb + " Account",
                    buttonClass: newStatus ? "btn-primary" : "btn-danger",
                    onSuccess: function (updatedUser) {
                        currentStandaloneUser = updatedUser;
                        renderStandaloneUserDetail(updatedUser);
                        showDetailSuccessBanner("Account '" + (updatedUser.username || user.username) + "' was successfully " + (newStatus ? "enabled." : "disabled."));
                    }
                });
            });
        }

        if (dpToggleRoleBtn) {
            dpToggleRoleBtn.addEventListener("click", function () {
                if (!currentStandaloneUser) return;
                var user = currentStandaloneUser;
                var isCurrentlyAdmin = user.role === "admin";
                var newRole = isCurrentlyAdmin ? "user" : "admin";
                var actionTitle = isCurrentlyAdmin ? "Demote to Standard User" : "Promote to Administrator";

                openConfirmModal({
                    userId: user.id,
                    payload: { role: newRole },
                    title: actionTitle + ": " + (user.username || ("#" + user.id)),
                    description: isCurrentlyAdmin
                        ? "Are you sure you want to revoke administrator privileges from '" + user.username + "'?"
                        : "Are you sure you want to grant full administrator privileges to '" + user.username + "'?",
                    warning: isCurrentlyAdmin
                        ? "This user will lose access to the administration dashboard, user directory, system metrics, and administrative controls."
                        : "Administrators have full visibility into system metrics, all registered accounts, storage allocations, and administrative controls.",
                    warningHeading: "Privilege Notice:",
                    buttonText: isCurrentlyAdmin ? "Revoke Admin Role" : "Grant Admin Role",
                    buttonClass: isCurrentlyAdmin ? "btn-danger" : "btn-primary",
                    onSuccess: function (updatedUser) {
                        currentStandaloneUser = updatedUser;
                        renderStandaloneUserDetail(updatedUser);
                        showDetailSuccessBanner("Role for '" + (updatedUser.username || user.username) + "' updated to " + (newRole === "admin" ? "Administrator." : "Standard User."));
                    }
                });
            });
        }

        if (dpEditQuotaBtn) {
            dpEditQuotaBtn.addEventListener("click", function () {
                if (!currentStandaloneUser) return;
                var user = currentStandaloneUser;
                openQuotaModal(user, function (updatedUser) {
                    currentStandaloneUser = updatedUser;
                    renderStandaloneUserDetail(updatedUser);
                    var quotaDesc = updatedUser.quota_bytes > 0 ? formatBytes(updatedUser.quota_bytes) : "Default";
                    showDetailSuccessBanner("Storage quota for '" + (updatedUser.username || user.username) + "' updated to " + quotaDesc + ".");
                });
            });
        }

        if (dpDeleteBtn) {
            dpDeleteBtn.addEventListener("click", function () {
                if (!currentStandaloneUser) return;
                if (dpCurrentAdminId !== null && Number(currentStandaloneUser.id) === dpCurrentAdminId) return;
                openDeleteModal(currentStandaloneUser, function (body, targetUser) {
                    var outcome = formatDeletionOutcome(body, targetUser && targetUser.username);
                    try {
                        window.sessionStorage.setItem(DELETE_NOTICE_KEY, JSON.stringify(outcome));
                    } catch (e) {}
                    window.location.href = "/admin/users";
                });
            });
        }

        if (dpRefreshBtn) {
            dpRefreshBtn.addEventListener("click", loadStandaloneUserDetail);
        }

        loadStandaloneUserDetail();
    }
})();
