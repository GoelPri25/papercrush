import { Redirect } from 'expo-router';

import { LoadingState } from '@/components/ui';
import { useApp } from '@/state/AppStore';

export default function Index() {
  const { hydrated } = useApp();
  if (!hydrated) return <LoadingState label="Warming up PaperCrush…" />;
  // Always open on the PaperCrush welcome page; returning users continue from there.
  return <Redirect href="/welcome" />;
}
