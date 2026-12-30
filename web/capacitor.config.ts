import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'pl.sedno.app',
  appName: 'Sedno',
  webDir: 'dist',
  server: {
    androidScheme: 'https',
  },
  android: {
    backgroundColor: '#F7F5F0',
    allowMixedContent: false,
  },
};

export default config;
