(function () {
  if (window.pywebview) return;

  const STORAGE_KEY = "grimvault_web_vaults_v1";
  function loadVaults() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (Array.isArray(saved) && saved.length) return saved;
    } catch (_) {}
    return [];
  }
  function saveVaults(list) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(list)); } catch (_) {}
  }

  let vaults = loadVaults();
  if (!vaults.length) {
    fetch("/api/seal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: "GrimVault Sealed Relic Payload",
        guardian: "The Mischievous Ghost",
        question: "What word seals the GrimVault?",
        answer: "grimvault"
      })
    })
      .then((r) => r.json())
      .then((res) => {
        vaults = [{
          id: "vault-1",
          name: "Sample_Grimoire",
          path: "C:\\Users\\Vault\\Sample_Grimoire",
          guardian: res.guardian || "The Mischievous Ghost",
          question: res.question || "What word seals the GrimVault?",
          encrypted_token: res.encrypted_token || "",
          attempts: 0,
          locked: true
        }];
        saveVaults(vaults);
      })
      .catch(() => {});
  }

  const handler = {
    get(_, method) {
      return async function (...args) {
        if (method.includes("folder") && method.includes("select")) {
          const idx = vaults.length + 1;
          return { status: "ok", path: "C:\\Users\\Vault\\Sealed_Folder_" + idx };
        }

        if (method.includes("lock") && !method.includes("unlock")) {
          const folderPath = args[0] || "C:\\Users\\Vault\\Sealed_Folder_" + (vaults.length + 1);
          const name = folderPath.split(/[\\/]/).pop() || "Sealed_Folder";
          const guardian = args[1] || "The Mischievous Ghost";
          const question = args[2] || "What is the secret passphrase?";
          const answer = String(args[3] || "grimvault");

          const res = await fetch("/api/seal", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: "Sealed contents of " + name, guardian, question, answer })
          }).then((r) => r.json());

          const vault = {
            id: "vault-" + Date.now(),
            name,
            path: folderPath,
            guardian,
            question,
            encrypted_token: res.encrypted_token,
            attempts: 0,
            locked: true
          };
          vaults.push(vault);
          saveVaults(vaults);
          return { status: "ok", success: true, vault, vaults, locked_folders: vaults };
        }

        if (method.includes("answer") || method.includes("verify") || method.includes("unlock")) {
          const target = vaults.find((v) => v.locked) || vaults[0];
          const guess = String(args[args.length - 1] || "");
          if (!target) return { status: "ok", unlocked: true, success: true };

          const res = await fetch("/api/unseal", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              encrypted_token: target.encrypted_token,
              answer: guess,
              attempts: target.attempts || 0
            })
          }).then((r) => r.json());

          if (res.unlocked) {
            target.locked = false;
            saveVaults(vaults);
            return {
              status: "ok",
              correct: true,
              unlocked: true,
              success: true,
              message: "Fernet key verified! Guardian steps aside.",
              vaults,
              locked_folders: vaults
            };
          }

          target.attempts = res.attempts || (target.attempts + 1);
          target.guardian = res.guardian_tier || target.guardian;
          saveVaults(vaults);
          return {
            status: "ok",
            correct: false,
            unlocked: false,
            success: false,
            attempts: target.attempts,
            guardian: target.guardian,
            message: res.message || "Wrong answer! The guardian grows stronger..."
          };
        }

        const active = vaults.find((v) => v.locked) || vaults[0];
        return {
          status: "ok",
          success: true,
          vaults,
          locked_folders: vaults,
          guardian: active ? active.guardian : "The Mischievous Ghost",
          question: active ? active.question : "What word seals the GrimVault?",
          attempts: active ? active.attempts : 0
        };
      };
    }
  };

  window.pywebview = { api: new Proxy({}, handler) };
  window.addEventListener("DOMContentLoaded", () => {
    window.dispatchEvent(new Event("pywebviewready"));
  });
})();