
import React, { useState } from 'react';
import { Button, Input } from '../UI/UI';
import { useAuth } from '../../context/AuthContext';
import { Loader2 } from 'lucide-react';

const RegisterForm: React.FC = () => {
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [formError, setFormError] = useState('');

  const { register, isLoading, error } = useAuth(); // Assuming AuthContext is compatible

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');

    if (!username || !email || !password || !confirmPassword) {
      setFormError('All fields are required');
      return;
    }

    if (password !== confirmPassword) {
      setFormError('Passwords do not match');
      return;
    }

    try {
      await register({ username, email, password });
    } catch (err) {
      // Error handling is likely done in context, but safety catch here
    }
  };

  return (
    <div className="w-full max-w-sm mx-auto space-y-8">
      <div className="text-center">
        <h2 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
          Create Account
        </h2>
      </div>

      <div className="bg-white py-8 px-6 sm:px-10 rounded-xl border border-slate-200 dark:bg-slate-900 dark:border-slate-800">
        <form className="space-y-5" onSubmit={handleSubmit}>
          {(error || formError) && (
            <div className="border border-red-200 bg-red-50 text-red-700 px-4 py-3 rounded-md text-sm dark:bg-red-950/30 dark:border-red-900 dark:text-red-300">
              {formError || error}
            </div>
          )}

          <Input
            label="User"
            name="username"
            required
            fullWidth
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
          />

          <Input
            label="Email"
            name="email"
            type="email"
            required
            fullWidth
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
          />

          <Input
            label="Password"
            name="password"
            type="password"
            required
            fullWidth
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
          />

          <Input
            label="Confirm Password"
            name="confirmPassword"
            type="password"
            required
            fullWidth
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            autoComplete="new-password"
          />

          <div>
            <Button type="submit" fullWidth disabled={isLoading}>
              {isLoading ? (
                <span className="flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin" /> Registering...
                </span>
              ) : 'Register'}
            </Button>
          </div>

          <div className="mt-4 flex items-center gap-3">
            <span className="flex-1 border-b border-slate-200 dark:border-slate-800"></span>
            <span className="text-xs text-center text-slate-400">or sign up with</span>
            <span className="flex-1 border-b border-slate-200 dark:border-slate-800"></span>
          </div>

          <Button
            type="button"
            variant="secondary"
            fullWidth
            onClick={() => {
              window.location.href = `${process.env.REACT_APP_API_URL || 'http://localhost:8000'}/auth/google/login`;
            }}
            className="mt-4"
          >
            <span className="flex items-center justify-center gap-2">
              <svg className="w-5 h-5" viewBox="0 0 24 24">
                <path
                  d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                  fill="#4285F4"
                />
                <path
                  d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                  fill="#34A853"
                />
                <path
                  d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                  fill="#FBBC05"
                />
                <path
                  d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                  fill="#EA4335"
                />
                <path d="M1 1h22v22H1z" fill="none" />
              </svg>
              Google
            </span>
          </Button>
        </form>
      </div>
    </div>
  );
};

export default RegisterForm;
