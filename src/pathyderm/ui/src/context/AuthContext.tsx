
import React, { createContext, useState, useContext, useEffect } from 'react';
import { authAPI } from '../services/api';
import jwt_decode from "jwt-decode";

interface User {
  id: string;
  username: string;
  email?: string;
  theme?: string;
  [key: string]: any;
}

interface AuthContextType {
  currentUser: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  login: (username: string, password: string) => Promise<boolean>;
  register: (userData: any) => Promise<boolean>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const isTokenValid = (token: string) => {
    if (!token) return false;
    try {
      const decoded: any = jwt_decode(token);
      const currentTime = Date.now() / 1000;
      return decoded.exp > currentTime;
    } catch (error) {
      return false;
    }
  };

  const loadUser = async () => {
    setIsLoading(true);
    const token = localStorage.getItem('token');

    if (token && isTokenValid(token)) {
      try {
        const response = await authAPI.getCurrentUser();
        setCurrentUser(response.data);
        setIsAuthenticated(true);
      } catch (error: any) {
        // Only clear the session if the server explicitly rejected the token (401/403)
        // This prevents the user from being logged out when the development server restarts (network error)
        if (error.response && (error.response.status === 401 || error.response.status === 403)) {
          localStorage.removeItem('token');
          setCurrentUser(null);
          setIsAuthenticated(false);
          setError('Session expired. Please login again.');
        } else {
          console.error("Failed to load user info (server might be down or restarting):", error);
          // We can't authenticate them right now, but we don't destroy their token
          setCurrentUser(null);
          setIsAuthenticated(false);
          setError('Connection error. Server might be restarting.');
        }
      }
    } else {
      localStorage.removeItem('token');
      setCurrentUser(null);
      setIsAuthenticated(false);
    }
    setIsLoading(false);
  };

  const login = async (username: string, password: string): Promise<boolean> => {
    setIsLoading(true);
    setError(null);
    try {
      const response = await authAPI.login(username, password);
      const { access_token } = response.data;
      localStorage.setItem('token', access_token);
      await loadUser();
      return true;
    } catch (error: any) {
      setError(error.response?.data?.detail || 'Login failed.');
      setIsLoading(false);
      return false;
    }
  };

  const register = async (userData: any): Promise<boolean> => {
    setIsLoading(true);
    setError(null);
    try {
      await authAPI.register(userData);
      return await login(userData.username, userData.password);
    } catch (error: any) {
      setError(error.response?.data?.detail || 'Registration failed.');
      setIsLoading(false);
      return false;
    }
  };

  const logout = () => {
    localStorage.removeItem('token');
    setCurrentUser(null);
    setIsAuthenticated(false);
  };

  useEffect(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const tokenFromUrl = urlParams.get('token');
    if (tokenFromUrl) {
      localStorage.setItem('token', tokenFromUrl);
      window.history.replaceState({}, document.title, window.location.pathname);
    }
    loadUser();
  }, []);

  return (
    <AuthContext.Provider value={{ currentUser, isAuthenticated, isLoading, error, login, register, logout }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
};
