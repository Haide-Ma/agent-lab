/* Access-token sign-in for design-platform LAN / reverse-proxy mode. */
(function () {
  "use strict";

  const form = document.getElementById("login-form");
  const input = document.getElementById("access-token");
  const submit = document.getElementById("login-submit");
  const errorEl = document.getElementById("login-error");
  const versionEl = document.getElementById("login-version");

  function showError(message) {
    errorEl.textContent = message;
    errorEl.hidden = false;
  }

  function clearError() {
    errorEl.textContent = "";
    errorEl.hidden = true;
  }

  function setBusy(busy) {
    submit.disabled = busy;
    submit.textContent = busy ? "正在验证…" : "进入工作台";
  }

  fetch("/api/health", { headers: { Accept: "application/json" } })
    .then((response) => response.json())
    .then((data) => {
      if (data && data.version) versionEl.textContent = "V" + data.version + " · DESKTOP / LAN";
    })
    .catch(() => {});

  let userInteracted = false;
  const markInteracted = () => {
    userInteracted = true;
  };
  input.addEventListener("pointerdown", markInteracted);
  input.addEventListener("keydown", markInteracted);
  input.addEventListener("input", clearError);
  const resetTokenInput = () => {
    input.value = "";
    userInteracted = false;
  };
  resetTokenInput();
  window.addEventListener("pageshow", () => {
    resetTokenInput();
    window.setTimeout(() => {
      if (!userInteracted) input.value = "";
    }, 80);
    window.setTimeout(() => {
      if (!userInteracted) input.value = "";
    }, 300);
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const token = input.value.trim();
    if (!token) {
      showError("请输入访问口令。");
      input.focus();
      return;
    }
    clearError();
    setBusy(true);
    try {
      const response = await fetch("/api/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ token }),
      });
      let data = {};
      try {
        data = await response.json();
      } catch (parseError) {
        data = {};
      }
      if (!response.ok) {
        showError(data.error || "访问验证失败，请稍后重试。");
        input.select();
        return;
      }
      window.location.replace("/");
    } catch (error) {
      showError("无法连接平台服务，请确认应用仍在运行，然后重试。");
    } finally {
      setBusy(false);
    }
  });
})();
