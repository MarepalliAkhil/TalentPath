import { useQuery } from '@tanstack/react-query';
import { api } from './api';
import type { TranslationInfo } from './messages';

/** D-185: whether translation is offered (the AI provider must be on) and the languages. */
export function useTranslation() {
  return useQuery({
    queryKey: ['translation-info'],
    queryFn: () => api<TranslationInfo>('/messages/translate'),
    staleTime: 5 * 60_000,
    retry: false,
  });
}
