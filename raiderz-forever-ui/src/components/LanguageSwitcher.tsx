import React from 'react';
import { useI18n } from '../i18n/I18nContext';
import { type Locale } from '../i18n/translations';

const LANGUAGES: { code: Locale; label: string }[] = [
  { code: 'en', label: 'EN' },
  { code: 'tr', label: 'TR' },
];

export const LanguageSwitcher: React.FC = () => {
  const { locale, setLocale } = useI18n();

  return (
    <div className="lang-bar" role="group" aria-label="Language switcher">
      {LANGUAGES.map((lang) => {
        const active = locale === lang.code;
        return (
          <button
            key={lang.code}
            type="button"
            className={`lang-pill ${active ? 'active' : ''}`}
            aria-pressed={active}
            onClick={() => setLocale(lang.code)}
          >
            {lang.label}
          </button>
        );
      })}
    </div>
  );
};