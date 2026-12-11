import { useCallback, useEffect, useRef, useState } from 'react';
import { type CharacterApiResponse, getCharacterProfile, getMeta } from './api/client';
import { ArmoryView } from './components/ArmoryView';
import { CompareView } from './components/CompareView';
import { LoadingScreen } from './components/LoadingScreen';
import { type CharacterSelection, SelectCharacter } from './components/SelectCharacter';
import { useI18n } from './i18n/I18nContext';
import {
  type CharacterName,
  type CharacterRoute,
  parseHash,
  routeKey,
  routeToHash,
  sameCharacter,
} from './route';
import './App.css';

const STORAGE_KEY = 'raiderz_forever_char_v2';

interface CompareTarget {
  region: string;
  a: CharacterName;
  b: CharacterName;
}

const toCompare = (route: CharacterRoute): CompareTarget | null =>
  route.vs
    ? {
        region: route.region,
        a: { firstName: route.firstName, lastName: route.lastName },
        b: route.vs,
      }
    : null;

export function App() {
  const { t } = useI18n();
  const [profile, setProfile] = useState<CharacterApiResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSelect, setShowSelect] = useState(false);
  const [compare, setCompare] = useState<CompareTarget | null>(null);
  const [patchVersion, setPatchVersion] = useState<string | undefined>(undefined);
  const didInitRef = useRef(false);
  const shownKeyRef = useRef<string | null>(null);
  // `hashchange` and `popstate` both fire on back/forward; handle each hash once.
  const handledHashRef = useRef<string>('');

  const pushRoute = useCallback((route: CharacterRoute) => {
    const hash = routeToHash(route);
    handledHashRef.current = hash;
    if (window.location.hash !== hash) window.history.pushState(null, '', hash);
  }, []);

  const runLoad = useCallback(
    async (selection: CharacterSelection, isRefresh = false) => {
      setError(null);
      if (isRefresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }

      try {
        const data = await getCharacterProfile({ ...selection, forceRefresh: isRefresh });
        const shown: CharacterSelection = {
          region: data.character.region,
          firstName: data.character.first_name,
          lastName: data.character.last_name,
        };
        setProfile(data);
        setShowSelect(false);
        setCompare(null);
        shownKeyRef.current = routeKey(shown);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(shown));
        pushRoute(shown);
      } catch (err: unknown) {
        // Keep the current profile on screen; the error is shown next to it.
        setError(err instanceof Error ? err.message : t.character.loadError);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [pushRoute, t.character.loadError],
  );

  useEffect(() => {
    if (didInitRef.current) return;
    didInitRef.current = true;

    getMeta()
      .then((meta) => setPatchVersion(meta.patch))
      .catch(() => undefined);

    // A shared link wins over the remembered character.
    handledHashRef.current = window.location.hash;
    const fromHash = parseHash(window.location.hash);
    if (fromHash) {
      const cmp = toCompare(fromHash);
      if (cmp) setCompare(cmp);
      else void runLoad(fromHash);
      return;
    }
    const saved = localStorage.getItem(STORAGE_KEY);
    if (!saved) return;
    try {
      const parsed = JSON.parse(saved) as CharacterSelection;
      if (parsed.region && parsed.firstName && parsed.lastName) void runLoad(parsed);
    } catch {
      localStorage.removeItem(STORAGE_KEY);
    }
  }, [runLoad]);

  // Back / forward and manual hash edits.
  useEffect(() => {
    const onNavigate = () => {
      const hash = window.location.hash;
      if (hash === handledHashRef.current) return;
      handledHashRef.current = hash;
      const next = parseHash(hash);
      if (!next) return;
      const cmp = toCompare(next);
      if (cmp) {
        setCompare(cmp);
      } else {
        setCompare(null);
        if (routeKey(next) !== shownKeyRef.current) void runLoad(next);
      }
    };
    window.addEventListener('hashchange', onNavigate);
    window.addEventListener('popstate', onNavigate);
    return () => {
      window.removeEventListener('hashchange', onNavigate);
      window.removeEventListener('popstate', onNavigate);
    };
  }, [runLoad]);

  const openCharacter = (region: string, who: CharacterName) =>
    void runLoad({ region, ...who });

  if (compare) {
    return (
      <CompareView
        key={routeKey({ region: compare.region, ...compare.a, vs: compare.b })}
        region={compare.region}
        a={compare.a}
        b={compare.b}
        onClose={() => openCharacter(compare.region, compare.a)}
        onOpen={(who) => openCharacter(compare.region, who)}
      />
    );
  }

  if (loading) {
    return <LoadingScreen title={t.loadingScreen.appTitle} subtitle={t.loadingScreen.appSubtitle} />;
  }

  if (!profile || showSelect) {
    return (
      <SelectCharacter
        loading={loading}
        error={error}
        onSubmitSelection={(selection) => void runLoad(selection, false)}
      />
    );
  }

  const me: CharacterName = {
    firstName: profile.character.first_name,
    lastName: profile.character.last_name,
  };

  return (
    <ArmoryView
      character={profile.character}
      rankings={profile.rankings}
      breakdown={profile.breakdown}
      refreshing={refreshing}
      error={error}
      patchVersion={patchVersion}
      onRefresh={() => void runLoad({ region: profile.character.region, ...me }, true)}
      onChangeCharacter={() => {
        setError(null);
        setShowSelect(true);
      }}
      onSelectPlayer={(firstName, lastName) =>
        openCharacter(profile.character.region, { firstName, lastName })
      }
      onCompare={(firstName, lastName) => {
        const other = { firstName, lastName };
        if (sameCharacter(me, other)) return;
        const target: CompareTarget = { region: profile.character.region, a: me, b: other };
        pushRoute({ region: target.region, ...target.a, vs: target.b });
        setCompare(target);
      }}
    />
  );
}

export default App;
