export type Locale = 'en' | 'tr';

export interface TranslationDictionary {
  brand: {
    tag: string;
    armoryTitle: string;
  };
  common: {
    loadingBoard: string;
    emptyBoard: string;
    unknown: string;
    emptySlotSuffix: string;
    rarityPrefix: string;
    defaultQuality: string;
    defaultPowerLabel: string;
    defaultRuleset: string;
  };
  freshness: {
    justNow: string;
    oneMinuteAgo: string;
    minutesAgo: (minutes: number) => string;
    hoursAgo: (hours: number) => string;
    hoursMinutesAgo: (hours: number, minutes: number) => string;
  };
  character: {
    levelPrefix: string;
    shortLevelPrefix: string;
    noRender: string;
    refreshButton: string;
    refreshingButton: string;
    changeCharacterButton: string;
    loadError: string;
    copyLink: string;
    linkCopied: string;
  };
  stats: {
    health: string;
    strength: string;
    agility: string;
    stamina: string;
    intellect: string;
    attackPower: string;
    spellPower: string;
  };
  ranking: {
    globalScope: string;
    guildScope: (guildName: string) => string;
    headlinePrefix: string;
    headlineMiddle: string;
    guildRosterHeadline: (rank: number, rosterTotal: number) => string;
    raiderzScoreLabel: string;
    pinnedYourRankLabel: string;
    sameRuleset: (ruleset: string) => string;
    allRulesets: string;
    specStanding: (percentile: number, total: number, spec: string) => string;
    tabs: {
      global: string;
      myGuild: string;
      all: string;
      role: string;
      class: string;
      spec: string;
    };
  };
  footer: {
    patchLabel: string;
    howToCalculate: string;
    formulaTitle: string;
    formulaText: string;
    formulaDescription: string;
  };
  compare: {
    button: string;
    short: string;
    withPlayer: (name: string) => string;
    formHint: (region: string) => string;
    go: string;
    title: string;
    back: string;
    loading: string;
    failed: (name: string, message: string) => string;
    leads: (name: string, points: string, percent: string) => string;
    tied: string;
    overview: string;
    stats: string;
    caps: string;
    gear: string;
    delta: string;
    rowScore: string;
    rowRole: string;
    rowLevel: string;
    rowRank: string;
    rowAvgIlvl: string;
    rowGearPoints: string;
    rowWeapon: string;
    rowCapEfficiency: string;
    rowLevelFactor: string;
    differentRoles: string;
  };
  score: {
    title: string;
    subtitle: string;
    summaryScore: string;
    levelFactor: string;
    capEfficiency: string;
    lostToCaps: string;
    gear: string;
    gearDetail: (avgIlvl: number, enchantPct: number) => string;
    colStat: string;
    colValue: string;
    colTarget: string;
    colPoints: string;
    capsTitle: string;
    capMet: string;
    capShort: (value: number, cap: number, lossPct: number) => string;
    capUnknown: string;
    historyTitle: string;
    historyEmpty: string;
    noticeSpec: string;
    noticeGearEstimated: (count: number) => string;
    noticeNoStats: string;
    weaponSetups: Record<string, string>;
    itemLevel: string;
    statNames: Record<string, string>;
  };
  loadingScreen: {
    defaultTitle: string;
    defaultSubtitle: string;
    appTitle: string;
    appSubtitle: string;
  };
  selectCharacter: {
    heading: string;
    description: string;
    regionLabel: string;
    firstNameLabel: string;
    firstNamePlaceholder: string;
    lastNameLabel: string;
    lastNamePlaceholder: string;
    submitButton: string;
    submittingButton: string;
  };
}

export const translations: Record<Locale, TranslationDictionary> = {
  en: {
    brand: {
      tag: 'RAIDERZ FOREVER',
      armoryTitle: 'Raiderz Forever Armory',
    },
    common: {
      loadingBoard: 'Loading leaderboard...',
      emptyBoard: 'No players found for this filter.',
      unknown: 'Unknown',
      emptySlotSuffix: 'Empty',
      rarityPrefix: 'Rarity',
      defaultQuality: 'COMMON',
      defaultPowerLabel: 'Power',
      defaultRuleset: 'Forever',
    },
    freshness: {
      justNow: 'Updated just now',
      oneMinuteAgo: 'Updated 1m ago',
      minutesAgo: (m) => `Updated ${m}m ago`,
      hoursAgo: (h) => `Updated ${h}h ago`,
      hoursMinutesAgo: (h, m) => `Updated ${h}h ${m}m ago`,
    },
    character: {
      levelPrefix: 'Level',
      shortLevelPrefix: 'Lvl',
      noRender: 'No Character Render',
      refreshButton: 'Refresh',
      refreshingButton: 'Refreshing...',
      changeCharacterButton: 'Change Character',
      loadError: 'Failed to load character data.',
      copyLink: 'Copy link',
      linkCopied: 'Link copied',
    },
    stats: {
      health: 'Health',
      strength: 'Strength',
      agility: 'Agility',
      stamina: 'Stamina',
      intellect: 'Intellect',
      attackPower: 'Attack Power',
      spellPower: 'Spell Power',
    },
    ranking: {
      globalScope: 'Raiderz Global Leaderboard',
      guildScope: (guildName) => `${guildName} Leaderboard`,
      headlinePrefix: 'You are',
      headlineMiddle: 'from',
      guildRosterHeadline: (rank, rosterTotal) =>
        `You are #${rank} from ${rosterTotal} guild roster`,
      raiderzScoreLabel: 'Raiderz Score:',
      pinnedYourRankLabel: 'Your Current Rank (Outside Top List)',
      sameRuleset: (r) => `Only ${r}`,
      allRulesets: 'All rulesets',
      specStanding: (p, total, spec) => `Scores higher than ${p}% of ${total} ${spec} characters`,
      tabs: {
        global: 'Global',
        myGuild: 'My Guild',
        all: 'All',
        role: 'Role',
        class: 'Class',
        spec: 'Spec',
      },
    },
    footer: {
      patchLabel: 'Patch',
      howToCalculate: 'How to calculate',
      formulaTitle: 'Raiderz Score Formula',
      formulaText: 'Score = 1000 × (0.6·Stats + 0.4·Gear) × CapEfficiency × (Level/60)^1.2',
      formulaDescription:
        '1000 is a level 60 character at every stat target with all caps met. Missing hit or expertise costs exactly that share of damage.',
    },
    compare: {
      button: 'Compare',
      short: 'vs',
      withPlayer: (name) => `Compare with ${name}`,
      formHint: (region) => `Compare with another ${region} character`,
      go: 'Compare',
      title: 'Character comparison',
      back: 'Back to armory',
      loading: 'Loading both characters...',
      failed: (name, message) => `${name}: ${message}`,
      leads: (name, points, percent) => `${name} leads by ${points} points (${percent})`,
      tied: 'Both characters have the same score',
      overview: 'Overview',
      stats: 'Stats',
      caps: 'Caps',
      gear: 'Gear',
      delta: 'Difference',
      rowScore: 'Raiderz Score',
      rowRole: 'Role',
      rowLevel: 'Level',
      rowRank: 'Global rank',
      rowAvgIlvl: 'Avg item level',
      rowGearPoints: 'Points from gear',
      rowWeapon: 'Weapon setup',
      rowCapEfficiency: 'Cap efficiency',
      rowLevelFactor: 'Level factor',
      differentRoles:
        'These characters play different roles, so their stats are judged against different targets.',
    },
    score: {
      title: 'Score breakdown',
      subtitle: 'Where your points come from',
      summaryScore: 'Score',
      levelFactor: 'Level factor',
      capEfficiency: 'Cap efficiency',
      lostToCaps: 'Lost to caps',
      gear: 'Gear',
      gearDetail: (ilvl, pct) => `Avg item level ${ilvl} · ${pct}% enchanted`,
      colStat: 'Stat',
      colValue: 'Value',
      colTarget: 'Target',
      colPoints: 'Points',
      capsTitle: 'Caps',
      capMet: 'Capped',
      capShort: (v, cap, loss) => `${v} / ${cap} · −${loss}%`,
      capUnknown: 'Not reported',
      historyTitle: 'Score history',
      historyEmpty: 'History builds up as the character is refreshed.',
      noticeSpec:
        'Spec could not be recognised, so a generic profile for the class is used. Treat the score as an estimate.',
      noticeGearEstimated: (n) =>
        `Item level is unavailable for ${n} ${n === 1 ? 'item' : 'items'}, so ${n === 1 ? 'it is' : 'they are'} estimated from item quality.`,
      noticeNoStats: 'Blizzard did not report stats, so only gear counts.',
      weaponSetups: {
        two_hand: 'Two-handed',
        dual_wield: 'Dual wield',
        one_hand: 'One-handed',
        ranged: 'Ranged',
      },
      itemLevel: 'Item Level',
      statNames: {
        spell_power: 'Spell Power',
        healing_power: 'Healing Power',
        attack_power: 'Attack Power',
        strength: 'Strength',
        agility: 'Agility',
        intellect: 'Intellect',
        stamina: 'Stamina',
        spirit: 'Spirit',
        mp5: 'MP5',
        crit: 'Crit %',
        haste: 'Haste %',
        spell_pen: 'Spell Penetration',
        weapon_dps: 'Weapon DPS',
        armor: 'Armor',
        block_chance: 'Block %',
        block_value: 'Block Value',
        melee_hit: 'Melee Hit %',
        ranged_hit: 'Ranged Hit %',
        spell_hit: 'Spell Hit %',
        expertise: 'Expertise %',
        defense: 'Defense',
      },
    },
    loadingScreen: {
      defaultTitle: 'Fetching Battle.net Data',
      defaultSubtitle: 'Character equipment, stats, and Raiderz Score are being calculated...',
      appTitle: 'Syncing Character',
      appSubtitle: 'Fetching Battle.net profile, gear, stats, and Raiderz Score...',
    },
    selectCharacter: {
      heading: 'Select Your Character',
      description:
        'Enter your WoW: Forever character region and full name to open the Armory and leaderboard.',
      regionLabel: 'Region',
      firstNameLabel: 'First Name',
      firstNamePlaceholder: 'First Name',
      lastNameLabel: 'Last Name',
      lastNamePlaceholder: 'Last Name',
      submitButton: 'Continue',
      submittingButton: 'Loading...',
    },
  },
  tr: {
    brand: {
      tag: 'RAIDERZ FOREVER',
      armoryTitle: 'Raiderz Forever Armory',
    },
    common: {
      loadingBoard: 'Liste yükleniyor...',
      emptyBoard: 'Bu filtrede henüz oyuncu yok.',
      unknown: 'Bilinmiyor',
      emptySlotSuffix: 'Boş',
      rarityPrefix: 'Nadirlik',
      defaultQuality: 'COMMON',
      defaultPowerLabel: 'Güç',
      defaultRuleset: 'Forever',
    },
    freshness: {
      justNow: 'Az önce güncel',
      oneMinuteAgo: '1 dk önce güncel',
      minutesAgo: (m) => `${m} dk önce güncel`,
      hoursAgo: (h) => `${h} sa önce güncel`,
      hoursMinutesAgo: (h, m) => `${h} sa ${m} dk önce güncel`,
    },
    character: {
      levelPrefix: 'Seviye',
      shortLevelPrefix: 'Svy',
      noRender: 'Karakter Görseli Yok',
      refreshButton: 'Yenile',
      refreshingButton: 'Yenileniyor...',
      changeCharacterButton: 'Karakter Değiştir',
      loadError: 'Karakter yüklenemedi.',
      copyLink: 'Bağlantıyı kopyala',
      linkCopied: 'Bağlantı kopyalandı',
    },
    stats: {
      health: 'Health',
      strength: 'Strength',
      agility: 'Agility',
      stamina: 'Stamina',
      intellect: 'Intellect',
      attackPower: 'Attack Power',
      spellPower: 'Spell Power',
    },
    ranking: {
      globalScope: 'Raiderz Global Sıralaması',
      guildScope: (guildName) => `${guildName} Sıralaması`,
      headlinePrefix: 'Sıralaman:',
      headlineMiddle: '/',
      guildRosterHeadline: (rank, rosterTotal) =>
        `Guild kadrosu (${rosterTotal}) arasından #${rank}. sıradasın`,
      raiderzScoreLabel: 'Raiderz Score:',
      pinnedYourRankLabel: 'Mevcut Sıran (İlk Liste Dışı)',
      sameRuleset: (r) => `Sadece ${r}`,
      allRulesets: "Tüm ruleset'ler",
      specStanding: (p, total, spec) => `${total} ${spec} karakterin %${p}'inden yüksek skorlu`,
      tabs: {
        global: 'Global',
        myGuild: 'Guildim',
        all: 'Tümü',
        role: 'Rol',
        class: 'Sınıf',
        spec: 'Spec',
      },
    },
    footer: {
      patchLabel: 'Patch',
      howToCalculate: 'Nasıl hesaplanır',
      formulaTitle: 'Raiderz Score Formülü',
      formulaText: 'Score = 1000 × (0.6·Stat + 0.4·Gear) × CapVerimi × (Seviye/60)^1.2',
      formulaDescription:
        "1000 puan: 60. seviye, tüm stat hedeflerinde ve tüm cap'ler dolu karakter. Eksik hit veya expertise, hasarın tam o oranını götürür.",
    },
    compare: {
      button: 'Karşılaştır',
      short: 'vs',
      withPlayer: (name) => `${name} ile karşılaştır`,
      formHint: (region) => `Başka bir ${region} karakteriyle karşılaştır`,
      go: 'Karşılaştır',
      title: 'Karakter karşılaştırma',
      back: 'Armory’ye dön',
      loading: 'İki karakter yükleniyor...',
      failed: (name, message) => `${name}: ${message}`,
      leads: (name, points, percent) => `${name} ${points} puan önde (${percent})`,
      tied: 'İki karakterin skoru eşit',
      overview: 'Genel',
      stats: 'Stat’lar',
      caps: 'Cap’ler',
      gear: 'Ekipman',
      delta: 'Fark',
      rowScore: 'Raiderz Score',
      rowRole: 'Rol',
      rowLevel: 'Seviye',
      rowRank: 'Global sıra',
      rowAvgIlvl: 'Ort. item level',
      rowGearPoints: 'Ekipmandan gelen puan',
      rowWeapon: 'Silah düzeni',
      rowCapEfficiency: 'Cap verimi',
      rowLevelFactor: 'Seviye çarpanı',
      differentRoles:
        'Bu karakterler farklı roller oynuyor, stat’ları farklı hedeflere göre değerlendirilir.',
    },
    score: {
      title: 'Skor dökümü',
      subtitle: 'Puanların nereden geldiği',
      summaryScore: 'Skor',
      levelFactor: 'Seviye çarpanı',
      capEfficiency: 'Cap verimi',
      lostToCaps: "Cap'ten kaybedilen",
      gear: 'Ekipman',
      gearDetail: (ilvl, pct) => `Ort. item level ${ilvl} · %${pct} enchant`,
      colStat: 'Stat',
      colValue: 'Değer',
      colTarget: 'Hedef',
      colPoints: 'Puan',
      capsTitle: "Cap'ler",
      capMet: 'Tamam',
      capShort: (v, cap, loss) => `${v} / ${cap} · −%${loss}`,
      capUnknown: 'Bildirilmedi',
      historyTitle: 'Skor geçmişi',
      historyEmpty: 'Karakter yenilendikçe geçmiş oluşur.',
      noticeSpec:
        'Spec tanınamadı, sınıfa özel genel bir profil kullanıldı. Skoru tahmini kabul et.',
      noticeGearEstimated: (n) =>
        `${n} parçanın item level bilgisi alınamadı, kaliteye göre tahmin edildi.`,
      noticeNoStats: 'Blizzard stat bildirmedi, sadece ekipman sayıldı.',
      weaponSetups: {
        two_hand: 'İki el',
        dual_wield: 'Çift silah',
        one_hand: 'Tek el',
        ranged: 'Menzilli',
      },
      itemLevel: 'Item Level',
      statNames: {
        spell_power: 'Spell Power',
        healing_power: 'Healing Power',
        attack_power: 'Attack Power',
        strength: 'Strength',
        agility: 'Agility',
        intellect: 'Intellect',
        stamina: 'Stamina',
        spirit: 'Spirit',
        mp5: 'MP5',
        crit: 'Crit %',
        haste: 'Haste %',
        spell_pen: 'Spell Penetration',
        weapon_dps: 'Silah DPS',
        armor: 'Armor',
        block_chance: 'Block %',
        block_value: 'Block Value',
        melee_hit: 'Melee Hit %',
        ranged_hit: 'Ranged Hit %',
        spell_hit: 'Spell Hit %',
        expertise: 'Expertise %',
        defense: 'Defense',
      },
    },
    loadingScreen: {
      defaultTitle: 'Battle.net Verisi Çekiliyor',
      defaultSubtitle: 'Karakter ekipmanları, istatistikler ve Raiderz Score hesaplanıyor...',
      appTitle: 'Karakter Senkronize Ediliyor',
      appSubtitle: 'Battle.net profili, ekipmanlar, istatistikler ve Raiderz Score güncelleniyor...',
    },
    selectCharacter: {
      heading: 'Karakterini Seç',
      description:
        'WoW: Forever karakterinin bölgesini ve ad-soyadını girerek Armory ve sıralama ekranını aç.',
      regionLabel: 'Bölge',
      firstNameLabel: 'Ad',
      firstNamePlaceholder: 'Ad',
      lastNameLabel: 'Soyad',
      lastNamePlaceholder: 'Soyad',
      submitButton: 'Devam Et',
      submittingButton: 'Yükleniyor...',
    },
  },
};