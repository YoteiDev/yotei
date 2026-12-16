/* Yotei Passkey helpers (WebAuthn) für das Adminpanel. */
(function () {
  function b64urlToBuffer(b64url) {
    const b64 = b64url.replace(/-/g, "+").replace(/_/g, "/");
    const pad = b64.length % 4 === 0 ? "" : "=".repeat(4 - (b64.length % 4));
    const bin = atob(b64 + pad);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes.buffer;
  }

  function bufferToB64url(buffer) {
    const bytes = new Uint8Array(buffer);
    let bin = "";
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  async function api(path, options) {
    const resp = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    });
    if (!resp.ok) {
      let detail = resp.statusText;
      try {
        const body = await resp.json();
        if (body.detail) detail = body.detail;
      } catch (e) { /* keep statusText */ }
      throw new Error(detail);
    }
    const contentType = resp.headers.get("content-type") || "";
    if (contentType.includes("application/json")) return resp.json();
    return resp.text();
  }

  function publicKeyFromOptions(options) {
    return {
      challenge: b64urlToBuffer(options.challenge),
      rp: options.rp,
      user: {
        id: b64urlToBuffer(options.user.id),
        name: options.user.name,
        displayName: options.user.displayName,
      },
      pubKeyCredParams: options.pubKeyCredParams,
      timeout: options.timeout,
      attestation: options.attestation,
      authenticatorSelection: options.authenticatorSelection,
      excludeCredentials: (options.excludeCredentials || []).map((c) => ({
        type: c.type,
        id: b64urlToBuffer(c.id),
        transports: c.transports,
      })),
    };
  }

  function credentialToJson(credential) {
    return {
      id: credential.id,
      rawId: bufferToB64url(credential.rawId),
      type: credential.type,
      response: {
        clientDataJSON: bufferToB64url(credential.response.clientDataJSON),
        attestationObject: bufferToB64url(credential.response.attestationObject),
        transports: typeof credential.response.getTransports === "function" ? credential.response.getTransports() : [],
      },
    };
  }

  function assertionToJson(credential) {
    return {
      id: credential.id,
      rawId: bufferToB64url(credential.rawId),
      type: credential.type,
      response: {
        clientDataJSON: bufferToB64url(credential.response.clientDataJSON),
        authenticatorData: bufferToB64url(credential.response.authenticatorData),
        signature: bufferToB64url(credential.response.signature),
        userHandle: credential.response.userHandle ? bufferToB64url(credential.response.userHandle) : null,
      },
    };
  }

  window.yoteiPasskeys = {
    async login(email) {
      const options = await api("/v1/auth/passkey/login/options", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      const publicKey = {
        challenge: b64urlToBuffer(options.challenge),
        rpId: options.rpId,
        timeout: options.timeout,
        userVerification: options.userVerification,
        allowCredentials: (options.allowCredentials || []).map((c) => ({
          type: c.type,
          id: b64urlToBuffer(c.id),
          transports: c.transports,
        })),
      };
      const credential = await navigator.credentials.get({ publicKey });
      if (!credential) throw new Error("Kein Passkey ausgewählt");
      return api("/v1/auth/passkey/login?web=" + (window.yoteiPasskeysWeb ? "1" : "0"), {
        method: "POST",
        body: JSON.stringify({
          email,
          challenge_id: options.challenge_id,
          credential: assertionToJson(credential),
        }),
      });
    },

    async register() {
      const config = await api("/v1/auth/passkey/config");
      const options = await api("/v1/auth/passkey/setup/options", { method: "POST", body: "{}" });
      const credential = await navigator.credentials.create({ publicKey: publicKeyFromOptions(options) });
      if (!credential) throw new Error("Kein Passkey erstellt");
      return api("/v1/auth/passkey/setup", {
        method: "POST",
        body: JSON.stringify({ challenge_id: options.challenge_id, credential: credentialToJson(credential) }),
      });
    },

    async list() {
      return api("/v1/auth/me/passkeys");
    },

    async remove(credId) {
      return api("/v1/auth/me/passkeys/" + encodeURIComponent(credId), { method: "DELETE" });
    },
  };
})();
