declare module 'virtual:repo-facts' {
  import type { RepoFacts } from '../build/repoFacts';

  const facts: RepoFacts;
  export default facts;
}

/** wss:// origin of the Render backend, derived from vercel.json at build time ('' until deployed). */
declare const __RENDER_WS_ORIGIN__: string;
/** '/brand/logo.svg' or '/brand/logo.png' when the file exists at build time, else ''. */
declare const __BRAND_LOGO__: string;
/** '/brand/me.webp' when the About me photo exists at build time, else ''. */
declare const __ABOUT_PHOTO__: string;
/** '/brand/resume.pdf' when the resume exists at build time, else ''. */
declare const __ABOUT_RESUME__: string;
