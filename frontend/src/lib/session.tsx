// Who is signed in and how far they are: logged out → age check → app.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { getMe, loadToken, saveToken, setLoggedOutHandler, type Me } from "./api";

type Session = {
  ready: boolean;
  me: Me | null;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
};

const Ctx = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [me, setMe] = useState<Me | null>(null);

  const refresh = useCallback(async () => {
    try {
      setMe((await loadToken()) ? await getMe() : null);
    } catch {
      setMe(null);
    }
  }, []);

  const logout = useCallback(async () => {
    await saveToken(null);
    setMe(null);
  }, []);

  useEffect(() => {
    setLoggedOutHandler(() => setMe(null));
    refresh().finally(() => setReady(true));
  }, [refresh]);

  return <Ctx.Provider value={{ ready, me, refresh, logout }}>{children}</Ctx.Provider>;
}

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}
