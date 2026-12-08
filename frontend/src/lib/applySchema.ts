import schemaJson from '@shared/application_schema.json';

/**
 * The application form's fields (D-144), shared with the backend and HIRA's chat:
 * shared/application_schema.json. The form's step checks and HIRA's questions both come from here.
 */
export type FieldKind =
  | 'phone'
  | 'text'
  | 'long_text'
  | 'yes_no'
  | 'date'
  | 'choice'
  | 'year'
  | 'score'
  | 'percent'
  | 'years'
  | 'roles'
  | 'lpa'
  | 'url'
  | 'screening'
  | 'resume'
  | 'consent';

export interface SchemaField {
  key: string;
  step: number;
  kind: FieldKind;
  label: string;
  required: boolean;
  error: string;
  min?: number;
  only_if?: Record<string, string>;
  chat?: boolean;
}

export interface ApplySchema {
  version: number;
  steps: string[];
  qualifications: string[];
  notice_periods: { value: string; label: string }[];
  fields: SchemaField[];
}

export const APPLY_SCHEMA = schemaJson as unknown as ApplySchema;

/** A value from the form's state by its dotted key ("compensation.expected_ctc_lpa"). */
export function valueAt(state: object, key: string): unknown {
  return key
    .split('.')
    .reduce<unknown>((acc, part) => (acc && typeof acc === 'object' ? (acc as Record<string, unknown>)[part] : undefined), state);
}

/** Is a required field filled in, by the same rules the backend's form serializer applies first? */
export function isFilled(field: SchemaField, value: unknown): boolean {
  if (field.kind === 'roles') return Array.isArray(value) && value.length > 0;
  if (field.kind === 'consent') return value === true;
  if (field.kind === 'year') return /^\d{4}$/.test(String(value ?? ''));
  if (field.kind === 'phone') return String(value ?? '').trim().length >= 7;
  if (typeof value === 'string') return value.trim().length >= (field.min ?? 1);
  return value !== undefined && value !== null && value !== '';
}
