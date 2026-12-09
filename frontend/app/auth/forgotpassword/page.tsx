"use client";

import Image from "next/image";
import { useState } from "react";

export default function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    setError("");
    setSuccess("");
    setSubmitting(true);

    try {
      const res = await fetch("/api/auth/forgotpassword", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });

      const data = await res.json();

      if (!res.ok) {
        setError(data.detail ?? "Unable to process your request.");
        return;
      }

      setSuccess(
        data.message ??
        "If an account exists for this email, a password reset link has been sent."
      );
    } catch {
      setError("Network error. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main>
      <div className="auth-box">
        <div className="auth-container">
          <div className="auth-item">
            <Image
              src="/StudySync.png"
              alt="StudySync logo"
              width={192}
              height={60}
              priority
            />

            <div className="auth-text">
              <h2>Forgot Password?</h2>
              <p>Enter your email address to recover your account.</p>
            </div>
          </div>

          <div className="auth-item">
            <form onSubmit={handleSubmit}>
              <div>
                <label htmlFor="email" className="sr-only">
                  Email Address
                </label>
                <input
                  type="email"
                  name="email"
                  id="email"
                  placeholder="Email Address"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  required
                  disabled={submitting}
                />
              </div>

              {error && <p className="auth-error" role="alert">{error}</p>}
              {success && (
                <p className="auth-success" role="status">
                  {success} Please check your inbox and spam folder.
                </p>
              )}

              <button className="buttons" type="submit" disabled={submitting}>
                {submitting ? "Sending..." : "Send Reset Link"}
              </button>
            </form>
          </div>

          <div className="auth-item">
            <p className="auth-text">
              Remember your password?{" "}
              <a href="/auth/signin" className="auth-link">
                Sign in
              </a>
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}