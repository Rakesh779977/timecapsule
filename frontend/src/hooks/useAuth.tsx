import React, { createContext, useCallback, useContext } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../services/apiClient';
import type { SessionInfo } from '../types/api';

interface AuthContextValue {
  session: SessionInfo | undefined;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();

  const { data: session, isLoading } = useQuery({
    queryKey: ['auth-session'],
    queryFn: api.getSession,
    retry: false,
    staleTime: 30_000,
  });

  const login = useCallback(
    async (email: string, password: string) => {
      await api.login(email, password);
      await queryClient.invalidateQueries({ queryKey: ['auth-session'] });
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    await api.logout();
    queryClient.setQueryData<SessionInfo>(['auth-session'], {
      authenticated: false,
      email: null,
      csrf_token: null,
    });
    queryClient.clear();
  }, [queryClient]);

  return (
    <AuthContext.Provider
      value={{
        session,
        isLoading,
        isAuthenticated: Boolean(session?.authenticated),
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
