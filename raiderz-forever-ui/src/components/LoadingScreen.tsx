import React from 'react';
import { useI18n } from '../i18n/I18nContext';

interface LoadingScreenProps {
  title?: string;
  subtitle?: string;
}

export const LoadingScreen: React.FC<LoadingScreenProps> = ({
  title,
  subtitle,
}) => {
  const { t } = useI18n();

  return (
    <div className="loading-overlay" role="status" aria-live="polite">
      <div className="loading-card">
        <div className="loading-spinner" />
        <span className="tag">{t.brand.tag}</span>
        <h3>{title ?? t.loadingScreen.defaultTitle}</h3>
        <p>{subtitle ?? t.loadingScreen.defaultSubtitle}</p>
        <div className="loading-bar">
          <div className="loading-bar-fill" />
        </div>
      </div>
    </div>
  );
};