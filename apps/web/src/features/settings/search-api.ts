import {
  getSettingsSearch,
  getSettingsSearchQueryKey,
  postSettingsSearchProviderIdTest,
  putSettingsSearchDefault,
  putSettingsSearchProviderId,
} from "@/shared/api";

import { searchSettingsSchema, searchTestSchema } from "./entities";
import type { SearchProviderId } from "./params";

export const searchSettingsQueryKey = getSettingsSearchQueryKey;

export async function readSearchSettings(signal: AbortSignal) {
  const { data } = await getSettingsSearch({ signal, throwOnError: true });
  return searchSettingsSchema.parse(data);
}

export async function saveSearchProvider(
  providerId: SearchProviderId,
  connection: { apiKey?: string; endpoint?: string },
) {
  const { data } = await putSettingsSearchProviderId({
    path: { provider_id: providerId },
    body: {
      ...(connection.apiKey !== undefined ? { api_key: connection.apiKey } : {}),
      ...(connection.endpoint !== undefined ? { endpoint: connection.endpoint } : {}),
    },
    throwOnError: true,
  });
  return searchSettingsSchema.parse(data);
}

export async function chooseDefaultSearchProvider(providerId: SearchProviderId | null) {
  const { data } = await putSettingsSearchDefault({
    body: { provider_id: providerId },
    throwOnError: true,
  });
  return searchSettingsSchema.parse(data);
}

export async function testSearchProvider(providerId: SearchProviderId) {
  const { data } = await postSettingsSearchProviderIdTest({
    path: { provider_id: providerId },
    throwOnError: true,
  });
  return searchTestSchema.parse(data);
}
