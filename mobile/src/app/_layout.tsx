import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold, Inter_700Bold } from '@expo-google-fonts/inter';
import { SpaceGrotesk_500Medium, SpaceGrotesk_700Bold } from '@expo-google-fonts/space-grotesk';
import { useFonts } from 'expo-font';
import { DarkTheme, DefaultTheme, Stack, ThemeProvider } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { AppStoreProvider } from '@/state/AppStore';
import { useTheme } from '@/theme/useTheme';

export default function RootLayout() {
  const { c, dark } = useTheme();
  // Text renders in the system font until these load (no blank splash).
  useFonts({
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
    SpaceGrotesk_500Medium,
    SpaceGrotesk_700Bold,
  });
  const base = dark ? DarkTheme : DefaultTheme;
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <ThemeProvider
        value={{
          ...base,
          colors: { ...base.colors, background: c.background, card: c.surface, primary: c.primary, text: c.text, border: c.border },
        }}>
        <AppStoreProvider>
          <StatusBar style={dark ? 'light' : 'dark'} />
          <Stack screenOptions={{ headerShadowVisible: false, contentStyle: { backgroundColor: c.background } }}>
            <Stack.Screen name="index" options={{ headerShown: false }} />
            <Stack.Screen name="welcome" options={{ headerShown: false }} />
            <Stack.Screen name="interests" options={{ title: 'Your interests' }} />
            <Stack.Screen name="looking-for" options={{ title: 'Looking for' }} />
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="paper/[id]" options={{ title: 'Profile', presentation: 'modal' }} />
          </Stack>
        </AppStoreProvider>
      </ThemeProvider>
    </GestureHandlerRootView>
  );
}
