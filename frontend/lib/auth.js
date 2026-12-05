"use client";

/**
 * Supabase phone (SMS OTP) login. Off unless NEXT_PUBLIC_SUPABASE_URL and
 * NEXT_PUBLIC_SUPABASE_ANON_KEY are set, so the app also runs without any account.
 */
import { createClient } from "@supabase/supabase-js";

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL;
const KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

export const authEnabled = Boolean(SUPABASE_URL && KEY);

let client = null;
function supabase() {
  if (!authEnabled) return null;
  if (!client) client = createClient(SUPABASE_URL, KEY, { auth: { persistSession: true, autoRefreshToken: true } });
  return client;
}

/** Current access token, refreshed if needed; null when logged out or auth is off. */
export async function getAccessToken() {
  const sb = supabase();
  if (!sb) return null;
  const { data } = await sb.auth.getSession();
  return data.session?.access_token ?? null;
}

/** "98765 43210" or "+91 98765 43210" -> "+919876543210"; null if not a valid Indian mobile. */
export function normalisePhone(input) {
  const digits = String(input).replace(/\D/g, "");
  const local = digits.length === 12 && digits.startsWith("91") ? digits.slice(2) : digits;
  return /^[6-9]\d{9}$/.test(local) ? `+91${local}` : null;
}

/** @param {string} phone E.164 */
export async function sendOtp(phone) {
  const { error } = await supabase().auth.signInWithOtp({ phone });
  if (error) throw error;
}

/** @param {string} phone @param {string} code */
export async function verifyOtp(phone, code) {
  const { data, error } = await supabase().auth.verifyOtp({ phone, token: code, type: "sms" });
  if (error) throw error;
  return data.session;
}

export async function signOut() {
  const sb = supabase();
  if (sb) await sb.auth.signOut();
}
