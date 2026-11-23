import { Redirect } from 'expo-router';

import { LoadingState } from '@/components/ui';
import { useApp } from '@/state/AppStore';

export default function Index() {
  const { hydrated, prefs } = useApp();
  if (!hydrated) return <LoadingState label="Warming up PaperCrush…" />;
  return <Redirect href={prefs.onboarded ? '/discover' : '/welcome'} />;
}
