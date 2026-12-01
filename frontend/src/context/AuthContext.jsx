import React, { createContext, useContext, useState, useEffect } from 'react';
import { authApi } from '../api/authApi';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let isMounted = true;
    const initAuth = async () => {
      try {
        const storedToken = localStorage.getItem('conf_auth_token');
        const storedUser = localStorage.getItem('conf_auth_user');
        if (storedToken && storedUser) {
          setToken(storedToken);
          setUser(JSON.parse(storedUser));
          try {
            const freshUser = await authApi.getMe();
            if (isMounted && freshUser) {
              setUser(freshUser);
              localStorage.setItem('conf_auth_user', JSON.stringify(freshUser));
            }
          } catch {
            // Keep existing local session unless explicitly logged out
          }
        }
      } catch (err) {
        console.error('Failed to parse stored authentication:', err);
        localStorage.removeItem('conf_auth_token');
        localStorage.removeItem('conf_auth_user');
      } finally {
        if (isMounted) setLoading(false);
      }
    };
    initAuth();
    return () => {
      isMounted = false;
    };
  }, []);

  const login = async ({ identifier, password, role }) => {
    const data = await authApi.login({ identifier, password, role });
    setUser(data.user);
    setToken(data.token);
    localStorage.setItem('conf_auth_token', data.token);
    localStorage.setItem('conf_auth_user', JSON.stringify(data.user));
    return data.user;
  };

  const logout = () => {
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
