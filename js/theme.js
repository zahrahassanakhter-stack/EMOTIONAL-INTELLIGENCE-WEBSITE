// Apply saved theme immediately
(function () {
    const savedTheme = localStorage.getItem("eqlab_theme");

    if (savedTheme === "dark") {
        document.documentElement.classList.add("dark-mode");
    }
})();

// Initialize toggle after page loads
document.addEventListener("DOMContentLoaded", function () {

    const toggle = document.getElementById("darkModeToggle");

    if (!toggle) return;

    // Set toggle according to saved preference
    toggle.checked =
        document.documentElement.classList.contains("dark-mode");

    toggle.addEventListener("change", function () {

        if (toggle.checked) {
            document.documentElement.classList.add("dark-mode");
            localStorage.setItem("eqlab_theme", "dark");
        } else {
            document.documentElement.classList.remove("dark-mode");
            localStorage.setItem("eqlab_theme", "light");
        }

    });

});