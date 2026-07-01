CREATE TABLE IF NOT EXISTS linked_accounts (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  discord_username VARCHAR(128) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  feather_user_uuid VARCHAR(64) NULL,
  feather_username VARCHAR(128) NULL,
  verified_at TIMESTAMP NULL,
  linked_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  link_method VARCHAR(32) NOT NULL DEFAULT 'manual',
  UNIQUE KEY uq_feather_user_id (feather_user_id)
);

ALTER TABLE linked_accounts
  ADD COLUMN IF NOT EXISTS verified_at TIMESTAMP NULL AFTER feather_username;

CREATE TABLE IF NOT EXISTS bot_settings (
  setting_key VARCHAR(64) PRIMARY KEY,
  setting_value VARCHAR(255) NOT NULL,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

INSERT INTO bot_settings (setting_key, setting_value)
VALUES ('maintenance_mode', 'off')
ON DUPLICATE KEY UPDATE setting_value = setting_value;

CREATE TABLE IF NOT EXISTS link_requests (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  discord_user_id VARCHAR(32) NOT NULL,
  discord_username VARCHAR(128) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  feather_user_uuid VARCHAR(64) NOT NULL,
  feather_username VARCHAR(128) NULL,
  token_hash CHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  expires_at TIMESTAMP NOT NULL,
  confirmed_at TIMESTAMP NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_link_requests_token_hash (token_hash),
  KEY idx_link_requests_discord_status (discord_user_id, status),
  KEY idx_link_requests_feather_status (feather_user_id, status)
);

CREATE TABLE IF NOT EXISTS daily_rewards (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  last_claimed_date DATE NULL,
  streak INT UNSIGNED NOT NULL DEFAULT 0,
  total_claims INT UNSIGNED NOT NULL DEFAULT 0,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_daily_linked_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS message_reward_stats (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  valid_message_count INT UNSIGNED NOT NULL DEFAULT 0,
  rewarded_batches INT UNSIGNED NOT NULL DEFAULT 0,
  level INT UNSIGNED NOT NULL DEFAULT 0,
  last_valid_at TIMESTAMP NULL,
  last_message_fingerprint CHAR(64) NULL,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_message_rewards_linked_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS voice_reward_stats (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  valid_voice_minutes INT UNSIGNED NOT NULL DEFAULT 0,
  rewarded_batches INT UNSIGNED NOT NULL DEFAULT 0,
  level INT UNSIGNED NOT NULL DEFAULT 0,
  last_counted_at TIMESTAMP NULL,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_voice_rewards_linked_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS credit_ledger (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  discord_user_id VARCHAR(32) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  source VARCHAR(32) NOT NULL,
  amount INT UNSIGNED NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  reason VARCHAR(255) NULL,
  feather_response JSON NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sent_at TIMESTAMP NULL,
  KEY idx_credit_ledger_user (discord_user_id),
  KEY idx_credit_ledger_status (status),
  CONSTRAINT fk_ledger_linked_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS qotd_rewards (
  thread_id VARCHAR(32) NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  ledger_id BIGINT UNSIGNED NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  rewarded_at TIMESTAMP NULL,
  PRIMARY KEY (thread_id, discord_user_id),
  KEY idx_qotd_rewards_user (discord_user_id),
  KEY idx_qotd_rewards_status (status),
  CONSTRAINT fk_qotd_rewards_linked_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shiritori_games (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  guild_id VARCHAR(32) NOT NULL,
  parent_channel_id VARCHAR(32) NOT NULL,
  thread_id VARCHAR(32) NOT NULL,
  started_by VARCHAR(32) NOT NULL,
  initial_word VARCHAR(64) NOT NULL,
  current_word VARCHAR(64) NOT NULL,
  required_letter VARCHAR(4) NOT NULL,
  last_user_id VARCHAR(32) NULL,
  winner_user_id VARCHAR(32) NULL,
  word_count INT UNSIGNED NOT NULL DEFAULT 0,
  status VARCHAR(16) NOT NULL DEFAULT 'active',
  end_reason VARCHAR(32) NULL,
  started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_play_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ended_at TIMESTAMP NULL,
  UNIQUE KEY uq_shiritori_thread (thread_id),
  KEY idx_shiritori_games_status_activity (status, last_play_at),
  KEY idx_shiritori_games_guild (guild_id, status)
);

CREATE TABLE IF NOT EXISTS shiritori_words (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  game_id BIGINT UNSIGNED NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  original_word VARCHAR(64) NOT NULL,
  normalized_word VARCHAR(64) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_shiritori_game_word (game_id, normalized_word),
  KEY idx_shiritori_words_game_user (game_id, discord_user_id),
  CONSTRAINT fk_shiritori_words_game
    FOREIGN KEY (game_id) REFERENCES shiritori_games(id)
    ON DELETE CASCADE,
  CONSTRAINT fk_shiritori_words_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shiritori_stats (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  valid_words INT UNSIGNED NOT NULL DEFAULT 0,
  games_played INT UNSIGNED NOT NULL DEFAULT 0,
  wins INT UNSIGNED NOT NULL DEFAULT 0,
  coins_earned INT UNSIGNED NOT NULL DEFAULT 0,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_shiritori_stats_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shiritori_game_rewards (
  game_id BIGINT UNSIGNED NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  amount INT UNSIGNED NOT NULL DEFAULT 0,
  ledger_id BIGINT UNSIGNED NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sent_at TIMESTAMP NULL,
  PRIMARY KEY (game_id, discord_user_id),
  CONSTRAINT fk_shiritori_rewards_game
    FOREIGN KEY (game_id) REFERENCES shiritori_games(id)
    ON DELETE CASCADE,
  CONSTRAINT fk_shiritori_rewards_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shiritori_daily_rewards (
  discord_user_id VARCHAR(32) NOT NULL,
  reward_date DATE NOT NULL,
  amount INT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (discord_user_id, reward_date),
  CONSTRAINT fk_shiritori_daily_account
    FOREIGN KEY (discord_user_id) REFERENCES linked_accounts(discord_user_id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS shiritori_dictionary (
  normalized_word VARCHAR(64) PRIMARY KEY,
  display_word VARCHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL,
  added_by VARCHAR(32) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS shiritori_word_cache (
  normalized_word VARCHAR(64) PRIMARY KEY,
  display_word VARCHAR(64) NOT NULL,
  status VARCHAR(16) NOT NULL,
  source VARCHAR(32) NOT NULL,
  checked_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_shiritori_word_cache_status (status),
  KEY idx_shiritori_word_cache_checked (checked_at)
);

CREATE TABLE IF NOT EXISTS activity_events (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  discord_user_id VARCHAR(32) NOT NULL,
  guild_id VARCHAR(32) NOT NULL,
  channel_id VARCHAR(32) NOT NULL,
  event_type VARCHAR(32) NOT NULL,
  points INT UNSIGNED NOT NULL DEFAULT 0,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_activity_user_created (discord_user_id, created_at),
  KEY idx_activity_type_created (event_type, created_at)
);

CREATE TABLE IF NOT EXISTS voice_sessions (
  discord_user_id VARCHAR(32) PRIMARY KEY,
  guild_id VARCHAR(32) NOT NULL,
  channel_id VARCHAR(32) NOT NULL,
  joined_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_counted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  muted TINYINT(1) NOT NULL DEFAULT 0,
  deafened TINYINT(1) NOT NULL DEFAULT 0,
  alone TINYINT(1) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS giveaways (
  id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  guild_id VARCHAR(32) NOT NULL,
  channel_id VARCHAR(32) NOT NULL,
  message_id VARCHAR(32) NOT NULL,
  created_by VARCHAR(32) NOT NULL,
  title VARCHAR(128) NOT NULL,
  description TEXT NOT NULL,
  prize_amount INT UNSIGNED NOT NULL,
  winner_count INT UNSIGNED NOT NULL DEFAULT 1,
  min_chat_level INT UNSIGNED NOT NULL DEFAULT 0,
  min_voice_level INT UNSIGNED NOT NULL DEFAULT 0,
  required_role_id VARCHAR(32) NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'active',
  ends_at TIMESTAMP NOT NULL,
  ended_at TIMESTAMP NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_giveaways_message (message_id),
  KEY idx_giveaways_status_ends (status, ends_at)
);

CREATE TABLE IF NOT EXISTS giveaway_entries (
  giveaway_id BIGINT UNSIGNED NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  bypass_used TINYINT(1) NOT NULL DEFAULT 0,
  entered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (giveaway_id, discord_user_id),
  KEY idx_giveaway_entries_user (discord_user_id),
  CONSTRAINT fk_giveaway_entries_giveaway
    FOREIGN KEY (giveaway_id) REFERENCES giveaways(id)
    ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS giveaway_rewards (
  giveaway_id BIGINT UNSIGNED NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  amount INT UNSIGNED NOT NULL,
  ledger_id BIGINT UNSIGNED NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  claim_expires_at TIMESTAMP NULL,
  claimed_at TIMESTAMP NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sent_at TIMESTAMP NULL,
  PRIMARY KEY (giveaway_id, discord_user_id),
  CONSTRAINT fk_giveaway_rewards_giveaway
    FOREIGN KEY (giveaway_id) REFERENCES giveaways(id)
    ON DELETE CASCADE
);

ALTER TABLE giveaway_rewards
  ADD COLUMN IF NOT EXISTS claim_expires_at TIMESTAMP NULL AFTER status,
  ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMP NULL AFTER claim_expires_at;

CREATE TABLE IF NOT EXISTS boost_rewards (
  guild_id VARCHAR(32) NOT NULL,
  discord_user_id VARCHAR(32) NOT NULL,
  feather_user_id BIGINT UNSIGNED NOT NULL,
  boosted_at DATETIME(6) NOT NULL,
  ledger_id BIGINT UNSIGNED NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  rewarded_at TIMESTAMP NULL,
  PRIMARY KEY (guild_id, discord_user_id, boosted_at),
  KEY idx_boost_rewards_user (discord_user_id),
  KEY idx_boost_rewards_status (status)
);
