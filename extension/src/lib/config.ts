/** The TalentPath address this build was made for (scripts/build.mjs sets VITE_SITE_URL). */
export const DEFAULT_SITE = (import.meta.env.VITE_SITE_URL as string | undefined) || 'http://localhost:5173';
export const BRAND = { primary: '#0E5270', ink: '#0B3048', lime: '#B9F12F', danger: '#B42318' };
