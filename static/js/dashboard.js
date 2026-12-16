document.addEventListener("DOMContentLoaded", function() {
    // Sidebar toggle functionality for mobile
    const toggleBtn = document.getElementById("sidebarToggle");
    const sidebar = document.getElementById("sidebar");
    const overlay = document.getElementById("sidebarOverlay");

    function setSidebarOpen(isOpen) {
        if (!sidebar || !overlay) return;
        sidebar.classList.toggle("show", isOpen);
        overlay.classList.toggle("show", isOpen);
        if (toggleBtn) {
            toggleBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
        }
    }

    if (toggleBtn && sidebar && overlay) {
        toggleBtn.addEventListener("click", function() {
            setSidebarOpen(!sidebar.classList.contains("show"));
        });

        overlay.addEventListener("click", function() {
            setSidebarOpen(false);
        });

        document.addEventListener("keydown", function(e) {
            if (e.key === "Escape" && sidebar.classList.contains("show")) {
                setSidebarOpen(false);
                toggleBtn.focus();
            }
        });
    }
});
