"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";

function getLoginError(detail: unknown, status: number): string {
  if (status === 422) {
    if (Array.isArray(detail)) {
      const fields = detail.flatMap((issue: unknown) => {
        if (
          typeof issue !== "object" ||
          issue === null ||
          !("loc" in issue) ||
          !Array.isArray(issue.loc)
        )
          return [];

        return issue.loc[0] === "body" ? [issue.loc[1]] : [];
      });

      if (fields.includes("email") && fields.includes("password")) {
        return "Please enter a valid email address and a password of at least 8 characters.";
      }

      if (fields.includes("email")) {
        return "Please enter a valid email address.";
      }

      if (fields.includes("password")) {
        return "Password must be at least 8 characters.";
      }
    }

    return "Please check your sign-in details and try again.";
  }

  return typeof detail === "string" && detail.trim()
    ? detail
    : "Unable to sign in. Please try again.";
}

export default function SignIn() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    const normalizedEmail = email.trim();

    if (!normalizedEmail) {
      setError("Please enter your email.");
      return;
    }

    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }

    try {
      const res = await fetch(`/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: normalizedEmail, password }),
      });
      const data = await res.json();

      if (!res.ok) {
        setError(getLoginError(data.detail, res.status));
        return;
      }

      localStorage.setItem("user_id", String(data.user.user_id));
      localStorage.setItem("auth_session", "authenticated");
      router.push("/dashboard");
      router.refresh();
    } catch {
      setError("Network error. Please try again.");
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
              <h2>Welcome</h2>
              <p>Sign In with your Study Sync account</p>
            </div>
          </div>
          <div className="auth-item">
            <form onSubmit={handleSubmit}>
              <div>
                <label htmlFor="email"></label>
                <input
                  type="email"
                  placeholder="Enter Email"
                  onChange={(e) => setEmail(e.target.value)}
                  name="email"
                  id="email"
                  value={email}
                  autoComplete="email"
                  aria-label="Email address"
                  required
                />
              </div>
              <div>
                <label htmlFor="pwd"></label>
                <input
                  type="password"
                  placeholder="Enter Password"
                  onChange={(e) => setPassword(e.target.value)}
                  name="pwd"
                  id="pwd"
                  value={password}
                  autoComplete="current-password"
                  aria-label="Password"
                  required
                />
              </div>

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <p className="auth-text">
                <a href="/auth/forgotpassword" className="auth-link">
                  Forgot password?
                </a>
              </p>

              <button className="buttons" type="submit">
                Continue
              </button>
            </form>
          </div>

          <div className="auth-item">
            <p className="auth-text">
              Don&apos;t have an account?{" "}
              <a href="/auth/signup" className="auth-link">
                Sign up
              </a>
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}
