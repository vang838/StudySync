"use client";

import Image from "next/image";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { isStrongPassword } from "@/lib/passwordRules";

export default function ResetPassword() {
    return (
        <Suspense fallback={<main><p role="status">Loading reset form...</p></main>}>
            <ResetPasswordForm />
        </Suspense>
    );
}

function ResetPasswordForm() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const [token] = useState(() => searchParams.get("token") ?? "");
    const [password, setPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [error, setError] = useState("");
    const [success, setSuccess] = useState("");
    const [submitting, setSubmitting] = useState(false);

    useEffect(() => {
        if (token) {
            window.history.replaceState(
                window.history.state,
                "",
                "/auth/resetpassword"
            );
        }
    }, [token]);

    async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (submitting) return;

        setError("");
        setSuccess("");

        if (!token) {
            setError("Invalid reset link. Please request a new password reset email.");
            return;
        }

        if (password !== confirmPassword) {
            setError("Passwords do not match.");
            return;
        }

        if (!isStrongPassword(password)) {
            setError(
                "Password must be at least 8 characters and include an uppercase letter and special character."
            );
            return;
        }

        setSubmitting(true);

        try {
            const res = await fetch("/api/auth/resetpassword", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ token, password }),
            });

            const data = await res.json();

            if (!res.ok) {
                setError(data.detail ?? "Unable to reset password.");
                return;
            }

            setSuccess(data.message ?? "Password reset successfully.");
            localStorage.removeItem("user_id");
            localStorage.removeItem("auth_session");
            router.replace("/auth/signin");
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
                            <h2>Reset Password</h2>
                            <p>Enter a new password for your StudySync account.</p>
                        </div>
                    </div>

                    <div className="auth-item">
                        <form onSubmit={handleSubmit}>
                            <div>
                                <label htmlFor="password" className="sr-only">
                                    New Password
                                </label>
                                <input
                                    type="password"
                                    name="password"
                                    id="password"
                                    placeholder="New Password"
                                    autoComplete="new-password"
                                    value={password}
                                    onChange={(event) => setPassword(event.target.value)}
                                    required
                                    disabled={submitting || !token}
                                />
                            </div>

                            <div>
                                <label htmlFor="confirmPassword" className="sr-only">
                                    Confirm Password
                                </label>
                                <input
                                    type="password"
                                    name="confirmPassword"
                                    id="confirmPassword"
                                    placeholder="Confirm Password"
                                    autoComplete="new-password"
                                    value={confirmPassword}
                                    onChange={(event) => setConfirmPassword(event.target.value)}
                                    required
                                    disabled={submitting || !token}
                                />
                            </div>

                            {!token && (
                                <p className="auth-error" role="alert">
                                    This reset link is missing its token.
                                    Please request a new link.
                                </p>
                            )}

                            {error && <p className="auth-error" role="alert">{error}</p>}
                            {success && (
                                <p className="auth-success" role="status">
                                    {success}
                                </p>
                            )}

                            <button
                                className="buttons"
                                type="submit"
                                disabled={submitting || !token}
                            >
                                {submitting ? "Resetting..." : "Reset Password"}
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