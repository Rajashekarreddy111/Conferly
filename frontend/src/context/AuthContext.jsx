import React, { createContext, useContext, useState, useEffect } from 'react';
import { authApi } from '../api/authApi';
import { clearApiCache } from '../api/apiClient';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(() => {
    try {
      const storedUser = localStorage.getItem('conf_auth_user');
      return storedUser ? JSON.parse(storedUser) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState(() => localStorage.getItem('conf_auth_token'));
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let isMounted = true;
    const validateSessionInBackground = async () => {
      const storedToken = localStorage.getItem('conf_auth_token');
      if (!storedToken) return;
      try {
        const freshUser = await authApi.getMe();
        if (isMounted && freshUser) {
          setUser(freshUser);
          localStorage.setItem('conf_auth_user', JSON.stringify(freshUser));
        }
      } catch (err) {
        if (isMounted && (err?.response?.status === 401 || err?.response?.status === 403)) {
          clearApiCache();
          setUser(null);
          setToken(null);
          localStorage.removeItem('conf_auth_token');
          localStorage.removeItem('conf_auth_user');
        }
      }
    };
    validateSessionInBackground();
    return () => {
      isMounted = false;
    };
  }, []);

  const login = async ({ identifier, password, role }) => {
    clearApiCache();
    const data = await authApi.login({ identifier, password, role });
    setUser(data.user);
    setToken(data.token);
    localStorage.setItem('conf_auth_token', data.token);
    localStorage.setItem('conf_auth_user', JSON.stringify(data.user));
    return data.user;
  };

  const logout = () => {
    clearApiCache();
    setUser(null);
    setToken(null);
    localStorage.removeItem('conf_auth_token');
    localStorage.removeItem('conf_auth_user');
  };

  const updateUser = (updatedFields) => {
    setUser((prev) => {
      const updated = { ...prev, ...updatedFields };
      localStorage.setItem('conf_auth_user', JSON.stringify(updated));
      return updated;
    });
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        isAuthenticated: !!user,
        loading,
        login,
        logout,
        updateUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
