import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "./api";
import type { User } from "./types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  changePassword: (current: string, next: string) => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    try {
      setUser(await api.me());
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401) {
        console.error(error);
      }
      setUser(null);
    }
  };

  useEffect(() => {
    // Session cookies survive page refreshes but expire when the browser closes.
    refresh().finally(() => setLoading(false));
  }, []);

  const value: AuthContextValue = {
    user,
    loading,
    refresh,
    login: async (username, password) => {
      setUser(await api.login(username, password));
    },
    register: async (username, password) => {
      await api.register(username, password);
      setUser(await api.login(username, password));
    },
    logout: async () => {
      await api.logout();
      setUser(null);
    },
    changePassword: async (current, next) => {
      await api.changePassword(current, next);
      setUser(null);
    },
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}
