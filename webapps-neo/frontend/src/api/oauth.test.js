import { describe, it, expect, beforeEach } from "vitest";
import {
  is_oauth,
  handle_oauth_callback,
  refresh_oauth_token,
  restore_oauth_session,
} from "./oauth.js";
import { create_mock_state } from "../test/helpers.js";
import { set_config } from "../config.js";

function restore_oauth_session_with_claims(state, claims) {
  const default_exp = Math.floor(Date.now() / 1000) + 3600; // expire in one hour
  const payload = btoa(JSON.stringify({ default_exp, ...claims }));
  sessionStorage.setItem("oauth_access_token", `header.${payload}.sig`);
  return restore_oauth_session(state);
};

// No VITE_AUTH_MODE is set in tests, so the runtime config resolves to "basic".
describe("api/oauth (basic mode defaults)", () => {
  let state;
  beforeEach(() => {
    state = create_mock_state();
    sessionStorage.clear();
    set_config(null);
  });

  it("reports is_oauth() === false when auth mode is not oauth2", () => {
    expect(is_oauth()).toBe(false);
  });

  it("handle_oauth_callback returns false when there is no code/verifier", async () => {
    expect(await handle_oauth_callback(state)).toBe(false);
  });

  it("refresh_oauth_token returns false without a stored refresh token", async () => {
    expect(await refresh_oauth_token(state)).toBe(false);
  });

  it("restore_oauth_session returns false without a stored access token", async () => {
    expect(await restore_oauth_session(state)).toBe(false);
  });

  it("restore_oauth_session refreshes (and fails) when the access token is expired", async () => {
    // exp far in the past -> is_token_expired -> refresh_oauth_token -> no refresh token -> false
    expect(await restore_oauth_session_with_claims(state, { exp: 1 })).toBe(false);
  });
});

describe("api/oauth (pkce user id)", () => {
  let state;
  beforeEach(() => {
    state = create_mock_state();
    sessionStorage.clear();
  });

  const use_pkce = (user_id_claim) =>
    set_config({
      authMode: "oauth2",
      oauth: {
        flow: "pkce",
        authority: "https://idp.example.com",
        userIdClaim: user_id_claim,
      },
    });

  const sub = "f3a1c2d4";
  const preferred_username = "demo";
  const email = "demo@example.com";
  const claims = { sub, preferred_username, email };

  it("defaults to preferred_username when no claim is configured", async () => {
    use_pkce(undefined);
    expect(await restore_oauth_session_with_claims(state, claims)).toBe(true);
    expect(state.auth.user.id.value).toBe(preferred_username);
  });

  it("falls back to preferred_username when the configured claim is missing", async () => {
    use_pkce("upn");
    expect(await restore_oauth_session_with_claims(state, claims)).toBe(true);
    expect(state.auth.user.id.value).toBe(preferred_username);
  });

  it("falls back to sub when neither claim is present", async () => {
    use_pkce("email");
    expect(await restore_oauth_session_with_claims(state, { sub: claims.sub })).toBe(true);
    expect(state.auth.user.id.value).toBe(sub);
  });

  it("takes the user id from the configured claim", async () => {
    use_pkce("email");
    expect(await restore_oauth_session_with_claims(state, claims)).toBe(true);
    expect(state.auth.user.id.value).toBe(email);
  });

});
