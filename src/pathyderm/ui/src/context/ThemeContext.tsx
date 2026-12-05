
import React, { createContext, useContext, useState, useEffect } from 'react';
import { useAuth } from './AuthContext';
import { userAPI } from '../services/api';

interface Theme {
  name: string;
  primary: string;
  'primary-rgb': string;
  secondary: string;
  accent: string;
  background: string;
  contentBg: string;
  sidebar: string;
  sidebarHover: string;
  navActive: string;
  text: string;
  textLight: string;
  textMuted: string;
  border: string;
  cardBg: string;
  success: string;
  warning: string;
  error: string;
  info: string;
  headerBg: string;
  headerText: string;
  panelBg: string;
  inputBg: string;
  dropdownBg: string;
  dropdownHover: string;
  shadow: string;
}

interface ThemeContextType {
  currentTheme: string;
  changeTheme: (themeName: string) => Promise<void>;
  themes: Record<string, Theme>;
  theme: Theme;
}

export const themes: Record<string, Theme> = {
  blue: {
    name: 'Ocean Blue',
    primary: '#1E88E5',
    'primary-rgb': '30, 136, 229',
    secondary: '#0D47A1',
    accent: '#90CAF9',
    background: '#F5F9FF',
    contentBg: '#FFFFFF',
    sidebar: '#1E3A5F',
    sidebarHover: '#0D47A1',
    navActive: '#0D47A1',
    text: '#2A3747',
    textLight: '#FFFFFF',
    textMuted: '#A4B8D3',
    border: '#E2E8F0',
    cardBg: '#FFFFFF',
    success: '#4CAF50',
    warning: '#FF9800',
    error: '#F44336',
    info: '#2196F3',
    headerBg: '#1E3A5F',
    headerText: '#FFFFFF',
    panelBg: '#FFFFFF',
    inputBg: '#F8FAFC',
    dropdownBg: '#FFFFFF',
    dropdownHover: '#F0F7FF',
    shadow: 'rgba(0, 0, 0, 0.1)',
  },
  red: {
    name: 'Ruby Red',
    primary: '#E53935',
    'primary-rgb': '229, 57, 53',
    secondary: '#B71C1C',
    accent: '#FFCDD2',
    background: '#FFF5F5',
    contentBg: '#FFFFFF',
    sidebar: '#8B2E2E',
    sidebarHover: '#B71C1C',
    navActive: '#B71C1C',
    text: '#3A2A2A',
    textLight: '#FFFFFF',
    textMuted: '#D4A6A6',
    border: '#EFE0E0',
    cardBg: '#FFFFFF',
    success: '#4CAF50',
    warning: '#FF9800',
    error: '#F44336',
    info: '#2196F3',
    headerBg: '#8B2E2E',
    headerText: '#FFFFFF',
    panelBg: '#FFFFFF',
    inputBg: '#FFF8F8',
    dropdownBg: '#FFFFFF',
    dropdownHover: '#FFF0F0',
    shadow: 'rgba(0, 0, 0, 0.1)',
  },
  violet: {
    name: 'Royal Purple',
    primary: '#7E57C2',
    'primary-rgb': '126, 87, 194',
    secondary: '#4527A0',
    accent: '#D1C4E9',
    background: '#F8F5FF',
    contentBg: '#FFFFFF',
    sidebar: '#503D8B',
    sidebarHover: '#3A2D66',
    navActive: '#3A2D66',
    text: '#2D2A3A',
    textLight: '#FFFFFF',
    textMuted: '#B9B0D6',
    border: '#E6E0F0',
    cardBg: '#FFFFFF',
    success: '#4CAF50',
    warning: '#FF9800',
    error: '#F44336',
    info: '#2196F3',
    headerBg: '#503D8B',
    headerText: '#FFFFFF',
    panelBg: '#FFFFFF',
    inputBg: '#F9F7FC',
    dropdownBg: '#FFFFFF',
    dropdownHover: '#F3EEFF',
    shadow: 'rgba(0, 0, 0, 0.1)',
  }
};

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { currentUser, isAuthenticated } = useAuth();

  const [currentTheme, setCurrentTheme] = useState(() => {
    const savedTheme = localStorage.getItem('theme');
    return savedTheme && themes[savedTheme] ? savedTheme : 'blue';
  });

  useEffect(() => {
    if (isAuthenticated && currentUser?.theme && themes[currentUser.theme]) {
      setCurrentTheme(currentUser.theme);
    }
  }, [isAuthenticated, currentUser]);

  useEffect(() => {
    const theme = themes[currentTheme];
    const root = document.documentElement;

    Object.entries(theme).forEach(([key, value]) => {
      if (key !== 'name') {
        root.style.setProperty(`--${key}`, value);
      }
    });

    localStorage.setItem('theme', currentTheme);
  }, [currentTheme]);

  const changeTheme = async (themeName: string) => {
    if (themes[themeName]) {
      setCurrentTheme(themeName);
      if (isAuthenticated) {
        try {
          await userAPI.updateTheme(themeName);
        } catch (error) {
          console.error('Failed to save theme preference:', error);
        }
      }
    }
  };

  return (
    <ThemeContext.Provider value={{
      currentTheme,
      changeTheme,
      themes,
      theme: themes[currentTheme]
    }}>
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = () => {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
};
