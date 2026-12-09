/** HIRA's first-login tours, one per role (Prompt 4). Each step points at an element with a matching
 * `data-tour` attribute; when that element is hidden (the menu on a phone) the card says where to look. */

export interface TourStep {
  target: string;
  title: string;
  text: string;
  /** Where to find it when the target is not on screen (phones: inside the menu). */
  where?: string;
  /** UI Part 3: a button on the card besides Next/Finish ("Open it now", "Watch the story"). */
  action?: 'open-recruiters' | 'watch-story';
}

const nav = (path: string) => `nav:${path}`;
const MENU = 'Open the menu at the top left to find it.';

const PROFILE: TourStep = {
  target: 'profile',
  title: 'Your profile',
  text: 'Your details, password, photo and which emails you get. You can take this tour again from here.',
};
const BELL: TourStep = {
  target: 'bell',
  title: 'Notifications',
  text: 'Everything that needs you lands here as it happens, and in your email.',
};
const ASK: TourStep = {
  target: 'ask-hira',
  title: 'Ask me anything',
  text: 'Ask me in plain words, Hinglish is fine. I answer from your own data and never make things up.',
};

/** UI Part 3: every tour ends by pointing at For recruiters (how it is built, with the evidence). */
export const FOR_RECRUITERS_STEP: TourStep = {
  target: 'for-recruiters',
  title: 'For recruiters',
  text: 'How this project is built, the story film, the quality evidence and its honest limits, on one public page.',
  action: 'open-recruiters',
};

const ROLE_TOURS: Record<string, TourStep[]> = {
  candidate: [
    {
      target: nav('/candidate'),
      title: 'My applications',
      text: 'Every application with its stage, what happens next and your assignment link when you get one.',
      where: MENU,
    },
    {
      target: nav('/jobs'),
      title: 'Browse jobs',
      text: 'Search open jobs by skill, place or work mode, then apply with your resume.',
      where: MENU,
    },
    {
      target: nav('/candidate/onboarding'),
      title: 'Onboarding',
      text: 'After you accept an offer, upload your joining documents here. They are encrypted and only HR sees them.',
      where: MENU,
    },
    {
      target: nav('/career'),
      title: 'Career map',
      text: 'The jobs you are closest to, the skills you are missing and a learning path, using the same score recruiters see.',
      where: MENU,
    },
    BELL,
    ASK,
    PROFILE,
  ],
  recruiter: [
    {
      target: nav('/recruiter'),
      title: 'Your overview',
      text: 'Your jobs and pipeline at a glance. I brief you here every time you sign in.',
      where: MENU,
    },
    {
      target: nav('/recruiter/jobs'),
      title: 'My jobs',
      text: 'Open a job for its ranked list, the pipeline board, the assignment and the interview plan.',
      where: MENU,
    },
    {
      target: nav('/hira'),
      title: 'HIRA activity',
      text: 'Everything I did for you: interviews scheduled, reminders, reschedules, and what needs you.',
      where: MENU,
    },
    {
      target: nav('/interviews'),
      title: 'My interviews',
      text: 'Interviews you are on, and scorecards waiting for your feedback.',
      where: MENU,
    },
    { target: nav('/offers'), title: 'Offers', text: 'Offers on your jobs and where each one is in its approvals.', where: MENU },
    { target: nav('/worktime'), title: 'Work time', text: 'Your own sign-in, check-in and hours by day.', where: MENU },
    BELL,
    PROFILE,
  ],
  manager: [
    {
      target: nav('/manager'),
      title: 'Your overview',
      text: 'Your hiring and your team. I tell you who is in, late or on leave when you sign in.',
      where: MENU,
    },
    {
      target: nav('/worktime'),
      title: 'Work time',
      text: 'Your team’s first login, last logout, check-in, check-out and hours, with a CSV export.',
      where: MENU,
    },
    {
      target: nav('/payroll'),
      title: 'Payroll',
      text: 'Enter a joiner’s monthly pay, review the draft, then finalise. Calculation only: nothing is paid.',
      where: MENU,
    },
    {
      target: nav('/leave/approvals'),
      title: 'Approvals',
      text: 'Leave and attendance corrections from your team, with clash warnings.',
      where: MENU,
    },
    { target: nav('/offers'), title: 'Offers', text: 'Offers for your department wait here for your approval before HR.', where: MENU },
    { target: nav('/team-calendar'), title: 'Team calendar', text: 'Who is off and when, with holidays.', where: MENU },
    PROFILE,
  ],
  employee: [
    {
      target: nav('/employee'),
      title: 'Your overview',
      text: 'Your day at a glance: check-in, leave balance and anything waiting for you.',
      where: MENU,
    },
    {
      target: nav('/attendance'),
      title: 'Attendance',
      text: 'Check in and out (no location is recorded) and fix a missed day.',
      where: MENU,
    },
    { target: nav('/leave'), title: 'Leave', text: 'Apply for leave and see the days counted before you send it.', where: MENU },
    { target: nav('/payroll'), title: 'Payroll', text: 'Your payslips, read only, with the days behind each one and a PDF.', where: MENU },
    {
      target: nav('/internal-jobs'),
      title: 'Internal jobs',
      text: 'Roles inside the company, with your match and the manager-notice rule up front.',
      where: MENU,
    },
    ASK,
    PROFILE,
  ],
  hr: [
    {
      target: nav('/hr'),
      title: 'Your overview',
      text: 'Hiring and people numbers. I brief you on HR rounds, offers and documents when you sign in.',
      where: MENU,
    },
    {
      target: nav('/hr/pipeline'),
      title: 'Hiring pipeline',
      text: 'Candidates sent to HR: HR round, offer, joining documents and Complete onboarding.',
      where: MENU,
    },
    { target: nav('/offers'), title: 'Offers', text: 'Draft, send and track offers after the department manager approves.', where: MENU },
    { target: nav('/analytics'), title: 'Analytics', text: 'Hiring and people analytics, each chart with a table and a CSV.', where: MENU },
    {
      target: nav('/hr/fairness'),
      title: 'Fairness check',
      text: 'Change only personal details and check the score never moves.',
      where: MENU,
    },
    { target: nav('/hr/settings'), title: 'HR settings', text: 'Leave rules, work policy and holidays per location.', where: MENU },
    BELL,
    PROFILE,
  ],
  admin: [
    {
      target: nav('/admin'),
      title: 'Your overview',
      text: 'The organisation at a glance. Admin manages accounts and settings, not candidates.',
      where: MENU,
    },
    {
      target: nav('/admin/staff'),
      title: 'People',
      text: 'Invite staff, assign roles and managers, deactivate accounts. Nobody is ever hard deleted.',
      where: MENU,
    },
    { target: nav('/admin/org'), title: 'Organisation', text: 'Companies, departments and locations.', where: MENU },
    {
      target: nav('/payroll'),
      title: 'Payroll',
      text: 'Every team’s payroll, and corrections to finalised months waiting for your approval.',
      where: MENU,
    },
    {
      target: nav('/admin/audit'),
      title: 'Audit log',
      text: 'Every sensitive action, who did it and when, without personal data.',
      where: MENU,
    },
    { target: nav('/admin/outbox'), title: 'Email log', text: 'Every email with its delivery status.', where: MENU },
    PROFILE,
  ],
};

export const TOURS: Record<string, TourStep[]> = Object.fromEntries(
  Object.entries(ROLE_TOURS).map(([role, steps]) => [role, [...steps, FOR_RECRUITERS_STEP]]),
);

export function tourFor(role: string): TourStep[] {
  return TOURS[role] ?? [];
}

/** UI Part 3: the visitor tour of the career site (no account), started from the home page. */
export const VISITOR_TOUR: TourStep[] = [
  {
    target: 'site-jobs',
    title: 'Jobs',
    text: 'Search open roles by skill, place or work mode. Every job lists its skills and how hiring works.',
  },
  { target: 'home-search', title: 'Search', text: 'Type a skill or a title, or pick a department.' },
  { target: 'ask-hira', title: 'Ask me', text: 'I answer questions about jobs and how hiring works here, in plain words.' },
  { ...FOR_RECRUITERS_STEP, target: 'site-for-recruiters' },
  {
    target: 'watch-story',
    title: 'Watch the story',
    text: 'One candidate’s path from the first search to the first payslip, in 60 seconds. No sound.',
    action: 'watch-story',
  },
];
export const VISITOR_TOUR_EVENT = 'tp-visitor-tour:start';

export const TOUR_START_EVENT = 'hira-tour:start';
