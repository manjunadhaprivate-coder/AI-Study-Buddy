/* Authentication form handlers for Register and Login pages */

(function () {
    "use strict";

    var utils = window.StudyBuddyUtils;

    function showAuthAlert(message, type) {
        var box = document.getElementById("authAlert");
        if (!box) return;
        box.className = "alert alert-" + (type || "error");
        box.textContent = message;
        box.classList.remove("hidden");
    }

    function hideAuthAlert() {
        var box = document.getElementById("authAlert");
        if (box) box.classList.add("hidden");
    }

    function evaluatePasswordStrength(pw) {
        var score = 0;
        if (pw.length >= 8) score++;
        if (/[A-Z]/.test(pw)) score++;
        if (/[a-z]/.test(pw)) score++;
        if (/[0-9]/.test(pw)) score++;
        if (/[^A-Za-z0-9]/.test(pw)) score++;
        return score;
    }

    document.addEventListener("DOMContentLoaded", function () {
        // Password visibility toggles
        document.querySelectorAll(".toggle-password").forEach(function (btn) {
            btn.addEventListener("click", function () {
                var target = document.getElementById(btn.getAttribute("data-target"));
                if (!target) return;
                var isPassword = target.type === "password";
                target.type = isPassword ? "text" : "password";
                btn.textContent = isPassword ? "Hide" : "Show";
            });
        });

        // Password strength live indicator
        var pwInput = document.getElementById("password");
        var strengthFill = document.getElementById("strengthFill");
        var strengthText = document.getElementById("strengthText");
        if (pwInput && strengthFill && strengthText) {
            pwInput.addEventListener("input", function () {
                var val = pwInput.value;
                var score = evaluatePasswordStrength(val);
                var widths = ["0%", "25%", "50%", "75%", "90%", "100%"];
                var labels = [
                    "Use at least 8 characters including uppercase, lowercase, and a number.",
                    "Weak — add uppercase, lowercase, and numbers.",
                    "Fair — keep adding required character types.",
                    "Almost strong — ensure 8+ chars with upper, lower, and digit.",
                    "Strong password!",
                    "Very strong password!",
                ];
                var colors = ["transparent", "#ef4444", "#f59e0b", "#3b82f6", "#10b981", "#6366f1"];
                strengthFill.style.width = val ? widths[score] : "0%";
                strengthFill.style.background = colors[score];
                strengthText.textContent = val ? labels[score] : labels[0];
            });
        }

        // Registration Form
        var registerForm = document.getElementById("registerForm");
        if (registerForm) {
            registerForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                hideAuthAlert();

                var fullName = document.getElementById("full_name").value.trim();
                var email = document.getElementById("email").value.trim();
                var password = document.getElementById("password").value;
                var confirmPassword = document.getElementById("confirm_password").value;
                var btn = document.getElementById("registerBtn");

                if (fullName.length < 2) {
                    showAuthAlert("Please enter your full name (at least 2 characters).", "error");
                    return;
                }
                if (!email || email.indexOf("@") === -1) {
                    showAuthAlert("Please enter a valid email address.", "error");
                    return;
                }
                if (password.length < 8 || !/[A-Z]/.test(password) || !/[a-z]/.test(password) || !/[0-9]/.test(password)) {
                    showAuthAlert("Password must be at least 8 characters and include uppercase, lowercase, and a number.", "error");
                    return;
                }
                if (password !== confirmPassword) {
                    showAuthAlert("Password and confirm password do not match.", "error");
                    return;
                }

                utils.setButtonLoading(btn, true, "Creating Account...");
                try {
                    var data = await utils.apiFetch("/api/auth/register", {
                        method: "POST",
                        body: JSON.stringify({
                            full_name: fullName,
                            email: email,
                            password: password,
                            confirm_password: confirmPassword,
                        }),
                    });
                    showAuthAlert(data.message || "Registration successful! Redirecting to login...", "success");
                    setTimeout(function () {
                        window.location.href = data.redirect || "/login?registered=1";
                    }, 900);
                } catch (err) {
                    showAuthAlert(err.message, "error");
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        // Login Form
        var loginForm = document.getElementById("loginForm");
        if (loginForm) {
            async function submitLoginCredentials(email, password, btn, loadingText) {
                hideAuthAlert();
                if (!email || !password) {
                    showAuthAlert("Please enter both your email address and password.", "error");
                    return;
                }
                utils.setButtonLoading(btn, true, loadingText || "Signing In...");
                try {
                    var data = await utils.apiFetch("/api/auth/login", {
                        method: "POST",
                        body: JSON.stringify({ email: email, password: password }),
                    });
                    showAuthAlert(data.message || "Signed in! Loading dashboard...", "success");
                    window.location.href = data.redirect || "/dashboard";
                } catch (err) {
                    showAuthAlert(err.message, "error");
                    utils.setButtonLoading(btn, false);
                }
            }

            loginForm.addEventListener("submit", function (e) {
                e.preventDefault();
                var email = document.getElementById("email").value.trim();
                var password = document.getElementById("password").value;
                var btn = document.getElementById("loginBtn");
                submitLoginCredentials(email, password, btn, "Signing In...");
            });

            var demoBtn = document.getElementById("demoLoginBtn");
            if (demoBtn) {
                demoBtn.addEventListener("click", function () {
                    var demoEmail = demoBtn.getAttribute("data-demo-email") || "";
                    var demoPassword = demoBtn.getAttribute("data-demo-password") || "";
                    document.getElementById("email").value = demoEmail;
                    document.getElementById("password").value = demoPassword;
                    submitLoginCredentials(demoEmail, demoPassword, demoBtn, "Opening Demo...");
                });
            }
        }
    });
})();
