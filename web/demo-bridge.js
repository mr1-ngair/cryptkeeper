(function () {
  if (window.pywebview) return;

  const demoVaults = [
    {
      id: "demo-1",
      name: "Sample_Grimoire",
      path: "C:\\Users\\Demo\\Desktop\\Sample_Grimoire",
      guardian: "The Mischievous Ghost",
      question: "What word seals the GrimVault?",
      answer: "grimvault",
      attempts: 0,
      locked: true
    }
  ];

  const handler = {
    get(_, method) {
      return async function (...args) {
        if (method.includes("folder") && method.includes("select")) {
          return { status: "ok", path: "C:\\Users\\Demo\\Desktop\\New_Secret_Vault" };
        }
        if (method.includes("lock") && !method.includes("unlock")) {
          const folderPath = args[0] || "C:\\Users\\Demo\\Desktop\\New_Secret_Vault";
          const name = folderPath.split(/[\\/]/).pop() || "Secret_Vault";
          const vault = {
            id: "demo-" + Date.now(),
            name,
            path: folderPath,
            guardian: args[1] || "The Mischievous Ghost",
            question: args[2] || "What is the secret passphrase?",
            answer: (args[3] || "open").toLowerCase().trim(),
            attempts: 0,
            locked: true
          };
          demoVaults.push(vault);
          return { status: "ok", success: true, vault, vaults: demoVaults };
        }
        if (method.includes("answer") || method.includes("verify") || method.includes("unlock")) {
          const target = demoVaults[0];
          const guess = String(args[args.length - 1] || "").toLowerCase().trim();
          if (!target) return { status: "ok", unlocked: true, success: true };
          if (guess === target.answer || guess === "grimvault") {
            target.locked = false;
            return {
              status: "ok",
              correct: true,
              unlocked: true,
              success: true,
              message: "The guardian steps aside. Vault unsealed!",
              vaults: demoVaults
            };
          }
          target.attempts += 1;
          return {
            status: "ok",
            correct: false,
            unlocked: false,
            success: false,
            attempts: target.attempts,
            message: "Wrong answer! The guardian grows stronger... (Hint: try 'grimvault')"
          };
        }
        return {
          status: "ok",
          success: true,
          vaults: demoVaults,
          locked_folders: demoVaults,
          guardian: demoVaults[0]?.guardian || "The Mischievous Ghost",
          question: demoVaults[0]?.question || "What word seals the GrimVault?",
          attempts: demoVaults[0]?.attempts || 0
        };
      };
    }
  };

  window.pywebview = { api: new Proxy({}, handler) };
  window.addEventListener("DOMContentLoaded", () => {
    window.dispatchEvent(new Event("pywebviewready"));
  });
})();
