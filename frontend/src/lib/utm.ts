export type UtmData = Record<string, string>;

const UTM_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"] as const;

export const readUtm = (): UtmData => {
  const params = new URLSearchParams(window.location.search);
  return UTM_KEYS.reduce<UtmData>((acc, key) => {
    const value = params.get(key);
    if (value) {
      acc[key] = value;
    }
    return acc;
  }, {});
};
