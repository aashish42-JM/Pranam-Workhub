// Pranam WorkHub Base & Dashboard UI Interactions

document.addEventListener("DOMContentLoaded", () => {
    // 1. Auto-dismiss non-error Bootstrap alerts after 5 seconds
    const alerts = document.querySelectorAll(".alert[data-auto-dismiss='true']");
    alerts.forEach((alertEl) => {
        window.setTimeout(() => {
            const alertInstance = bootstrap.Alert.getOrCreateInstance(alertEl);
            alertInstance.close();
        }, 5000);
    });

    // 2. Desktop sidebar collapse toggle (persisted in localStorage)
    const collapseBtn = document.getElementById("sidebarCollapseBtn");
    const STORAGE_KEY = "pranam_workhub_sidebar_collapsed";

    if (window.localStorage.getItem(STORAGE_KEY) === "true") {
        document.body.classList.add("wh-sidebar-collapsed");
    }

    if (collapseBtn) {
        collapseBtn.addEventListener("click", () => {
            const isCollapsed = document.body.classList.toggle("wh-sidebar-collapsed");
            window.localStorage.setItem(STORAGE_KEY, String(isCollapsed));
        });
    }

    // 3. Password visibility toggle on login / auth forms
    document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const targetId = btn.getAttribute("data-toggle-password");
            const input = document.getElementById(targetId);
            const icon = btn.querySelector("i");
            if (!input) return;

            const show = input.type === "password";
            input.type = show ? "text" : "password";
            btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
            if (icon) {
                icon.className = show ? "bi bi-eye-slash" : "bi bi-eye";
            }
        });
    });

    // 4. Optional loading button indicator for real form submissions
    document.querySelectorAll("form[data-loading-submit]").forEach((form) => {
        form.addEventListener("submit", () => {
            const submitBtn = form.querySelector("button[type='submit']");
            if (!submitBtn) return;
            submitBtn.disabled = true;
            const spinner = submitBtn.querySelector(".wh-btn-spinner");
            if (spinner) {
                spinner.classList.remove("d-none");
            }
        });
    });
});
