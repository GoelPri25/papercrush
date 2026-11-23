import { Tabs } from 'expo-router/tabs';
import { Text } from 'react-native';

import { useApp } from '@/state/AppStore';
import { useTheme } from '@/theme/useTheme';

const icon = (glyph: string) =>
  function TabIcon({ focused }: { focused: boolean }) {
    return <Text style={{ fontSize: 20, opacity: focused ? 1 : 0.55 }}>{glyph}</Text>;
  };

export default function TabsLayout() {
  const { c } = useTheme();
  const { library } = useApp();
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: c.primary,
        tabBarInactiveTintColor: c.textMuted,
        tabBarStyle: { backgroundColor: c.surface, borderTopColor: c.border },
        headerStyle: { backgroundColor: c.background },
        headerShadowVisible: false,
        headerTitleStyle: { fontWeight: '800' },
      }}>
      <Tabs.Screen name="discover" options={{ title: 'Discover', tabBarIcon: icon('💘') }} />
      <Tabs.Screen name="search" options={{ title: 'Search', tabBarIcon: icon('🔎') }} />
      <Tabs.Screen
        name="matches"
        options={{
          title: 'Matches',
          tabBarIcon: icon('📚'),
          tabBarBadge: library.matches.length || undefined,
          tabBarAccessibilityLabel: `Matches, ${library.matches.length} saved`,
        }}
      />
      <Tabs.Screen name="profile" options={{ title: 'You', tabBarIcon: icon('🙂') }} />
    </Tabs>
  );
}
