-- 目标库：MySQL 8（选型待确认，切 Postgres 只需改类型与自增写法）
-- 原则：**用户是我们自己的**（event_users.uid 是全站主键），主站统一登录只是挂在上面的一条身份绑定
--       （event_user_identities），登录方式可换、数据不搬家；百元大钞与 TokenPay 分账，两张表不合并。

CREATE TABLE event_configs (
  event_id       VARCHAR(32) PRIMARY KEY,
  opens_at       DATETIME NOT NULL,
  reallocate_until DATETIME NOT NULL,
  close_at       DATETIME NOT NULL,
  initial_notes  INT NOT NULL DEFAULT 3,
  note_value     INT NOT NULL DEFAULT 100,
  share_daily_limit INT NOT NULL DEFAULT 3,
  max_works_per_creator INT NOT NULL DEFAULT 3,
  reallocation_limit INT NOT NULL DEFAULT 3,
  trading_enabled TINYINT(1) NOT NULL DEFAULT 1,
  awards_published TINYINT(1) NOT NULL DEFAULT 0,
  headline       VARCHAR(255) NOT NULL DEFAULT '',
  updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 活动用户：uid 由我们自己生成，不引用、不依赖主站 id
CREATE TABLE event_users (
  uid              VARCHAR(64) PRIMARY KEY,
  nickname         VARCHAR(64) NOT NULL,
  avatar_url       VARCHAR(512) NULL,
  balance          INT NOT NULL DEFAULT 0,
  reallocations_used INT NOT NULL DEFAULT 0,
  status           ENUM('active','frozen') NOT NULL DEFAULT 'active',
  source           ENUM('sso','local','dev') NOT NULL DEFAULT 'local',
  initial_granted  TINYINT(1) NOT NULL DEFAULT 1,
  device_id        VARCHAR(64) NULL,
  ip_hash          CHAR(16) NULL,
  risk_flags       JSON NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at     DATETIME NULL,
  updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_device (device_id),
  KEY idx_source (source)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 外部身份绑定：provider + external_id 唯一指向一个 uid
-- provider: linkgen（主站统一登录）/ device（设备指纹）/ invite（邀请码归因）
CREATE TABLE event_user_identities (
  provider       VARCHAR(32) NOT NULL,
  external_id    VARCHAR(128) NOT NULL,
  uid            VARCHAR(64) NOT NULL,
  nickname       VARCHAR(64) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_used_at   DATETIME NULL,
  PRIMARY KEY (provider, external_id),
  KEY idx_uid (uid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 用户行为事件流：漏斗/留存/归因的数据底座，只追加
CREATE TABLE event_user_events (
  event_id       CHAR(36) PRIMARY KEY,
  uid            VARCHAR(64) NOT NULL,
  type           VARCHAR(48) NOT NULL,
  payload        JSON NULL,
  ip_hash        CHAR(16) NULL,
  device_id      VARCHAR(64) NULL,
  user_agent     VARCHAR(255) NULL,
  request_id     VARCHAR(48) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_uid_time (uid, created_at),
  KEY idx_type_time (type, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE event_works (
  work_id        CHAR(36) PRIMARY KEY,
  event_id       VARCHAR(32) NOT NULL,
  activity_id    VARCHAR(32) NOT NULL DEFAULT 'vibe2026',
  number         VARCHAR(16) NOT NULL,
  title          VARCHAR(120) NOT NULL,
  description    TEXT NOT NULL,
  category       VARCHAR(32) NOT NULL,
  cover_url      VARCHAR(512) NULL,
  demo_url       VARCHAR(512) NOT NULL,
  video_url      VARCHAR(512) NULL,
  token_pay      TINYINT(1) NOT NULL DEFAULT 0,
  author         VARCHAR(64) NOT NULL,
  author_id      VARCHAR(64) NOT NULL,
  status         ENUM('pending','listed','rejected','halted') NOT NULL DEFAULT 'pending',
  reject_reason  VARCHAR(255) NULL,
  halted_reason  VARCHAR(255) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_number (event_id, number),
  KEY idx_author (author_id),
  KEY idx_status (event_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 持仓：同一账号同一作品一行，金额单位元（1 张 = 100 元 = 100 票）
CREATE TABLE event_holdings (
  account_id     VARCHAR(64) NOT NULL,
  work_id        CHAR(36) NOT NULL,
  amount         INT NOT NULL,
  updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id, work_id),
  KEY idx_work (work_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 投票流水：只追加，不改金额；风控剔除用 status
CREATE TABLE event_investments (
  investment_id  CHAR(36) PRIMARY KEY,
  account_id     VARCHAR(64) NOT NULL,
  work_id        CHAR(36) NOT NULL,
  amount         INT NOT NULL,
  comment        VARCHAR(500) NOT NULL,
  status         ENUM('valid','excluded') NOT NULL DEFAULT 'valid',
  excluded_reason VARCHAR(255) NULL,
  idempotency_key VARCHAR(64) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_idem (idempotency_key),
  KEY idx_account_time (account_id, created_at),
  KEY idx_work_time (work_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE event_reviews (
  review_id      CHAR(36) PRIMARY KEY,
  account_id     VARCHAR(64) NOT NULL,
  work_id        CHAR(36) NOT NULL,
  comment        VARCHAR(500) NOT NULL,
  status         ENUM('published','hidden') NOT NULL DEFAULT 'published',
  risk_score     DECIMAL(4,2) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_work_time (work_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 分享发钞：按自然日封顶，唯一键保证幂等
CREATE TABLE event_share_claims (
  account_id     VARCHAR(64) NOT NULL,
  claim_day      DATE NOT NULL,
  notes          INT NOT NULL DEFAULT 1,
  source         VARCHAR(32) NOT NULL DEFAULT 'share_click',
  share_event_id VARCHAR(64) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id, claim_day, share_event_id),
  UNIQUE KEY uk_share_event (share_event_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 每日 12:00 榜单快照；12/28–12/30 只落库不对外
CREATE TABLE event_rankings (
  snapshot_date  DATE NOT NULL,
  board          VARCHAR(16) NOT NULL,
  payload        JSON NOT NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (snapshot_date, board)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE event_awards (
  award_id       CHAR(36) PRIMARY KEY,
  event_id       VARCHAR(32) NOT NULL,
  award_type     VARCHAR(32) NOT NULL,
  rank_no        INT NULL,
  account_id     VARCHAR(64) NULL,
  work_id        CHAR(36) NULL,
  share_of_pool  DECIMAL(8,6) NULL,
  payload        JSON NULL,
  published      TINYINT(1) NOT NULL DEFAULT 0,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_type (award_type, rank_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 后台操作留痕（本期不分级权限，只留痕）
CREATE TABLE event_admin_audit (
  audit_id       BIGINT AUTO_INCREMENT PRIMARY KEY,
  actor_id       VARCHAR(64) NOT NULL,
  action         VARCHAR(64) NOT NULL,
  target         VARCHAR(128) NULL,
  outcome        VARCHAR(16) NOT NULL DEFAULT 'ok',
  detail         VARCHAR(500) NULL,
  ip_hash        CHAR(16) NULL,
  device_id      VARCHAR(64) NULL,
  user_agent     VARCHAR(255) NULL,
  request_id     VARCHAR(48) NULL,
  before_state   JSON NULL,
  after_state    JSON NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_actor_time (actor_id, created_at),
  KEY idx_action_time (action, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- TokenPay 调用记录：与百元大钞分账，只做体验与分润统计
CREATE TABLE event_token_calls (
  call_id        CHAR(36) PRIMARY KEY,
  account_id     VARCHAR(64) NULL,
  work_id        CHAR(36) NOT NULL,
  tokens         BIGINT NOT NULL,
  provider       VARCHAR(32) NOT NULL DEFAULT 'tokenpay',
  provider_ref   VARCHAR(128) NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_provider_ref (provider_ref),
  KEY idx_work (work_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
