SET NAMES utf8mb4;

CREATE TABLE `agent_run`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `run_no` varchar(64) NOT NULL,
  `app_id` int NULL DEFAULT NULL,
  `session_id` int NULL DEFAULT NULL,
  `message_id` int NULL DEFAULT NULL,
  `user_id` int NULL DEFAULT NULL,
  `run_type` varchar(100) NULL DEFAULT NULL,
  `run_status` varchar(50) NOT NULL DEFAULT '运行中',
  `current_step` int NOT NULL DEFAULT 0,
  `total_step` int NOT NULL DEFAULT 0,
  `retrieve_count` int NOT NULL DEFAULT 0,
  `rewrite_count` int NOT NULL DEFAULT 0,
  `input_snapshot` text NULL,
  `output_summary` longtext NULL,
  `error_message` varchar(500) NULL DEFAULT NULL,
  `start_time` datetime NULL DEFAULT NULL,
  `end_time` datetime NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_agent_run_no`(`run_no` ASC) USING BTREE,
  INDEX `idx_agent_run_session`(`session_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `agent_step`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `run_id` int NOT NULL,
  `step_index` int NOT NULL DEFAULT 0,
  `step_name` varchar(255) NULL DEFAULT NULL,
  `node_name` varchar(100) NULL DEFAULT NULL,
  `tool_code` varchar(100) NULL DEFAULT NULL,
  `request_params` text NULL,
  `response_result` longtext NULL,
  `step_status` varchar(50) NOT NULL DEFAULT '运行中',
  `error_message` varchar(500) NULL DEFAULT NULL,
  `start_time` datetime NULL DEFAULT NULL,
  `end_time` datetime NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_agent_step_run`(`run_id` ASC, `step_index` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `ai_model_config`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `model_type` varchar(50) NOT NULL,
  `provider` varchar(100) NULL DEFAULT NULL,
  `protocol` varchar(50) NOT NULL DEFAULT 'OpenAI兼容',
  `base_url` varchar(500) NULL DEFAULT NULL,
  `api_key` varchar(500) NULL DEFAULT NULL,
  `model_name` varchar(255) NULL DEFAULT NULL,
  `dimension` int NULL DEFAULT NULL,
  `enabled` varchar(10) NOT NULL DEFAULT '是',
  `remark` varchar(500) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_model_config_type`(`model_type` ASC, `enabled` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `chat_message`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `session_id` int NOT NULL,
  `role` varchar(20) NOT NULL,
  `content` longtext NULL,
  `rewritten_query` varchar(1000) NULL DEFAULT NULL,
  `strategy_snapshot` text NULL,
  `agent_run_id` int NULL DEFAULT NULL,
  `prompt_tokens` int NULL DEFAULT NULL,
  `completion_tokens` int NULL DEFAULT NULL,
  `finish_reason` varchar(50) NULL DEFAULT NULL,
  `error_message` varchar(500) NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_chat_message_session`(`session_id` ASC, `id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `chat_session`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `session_no` varchar(64) NOT NULL,
  `app_id` int NOT NULL,
  `user_id` int NULL DEFAULT NULL,
  `title` varchar(255) NULL DEFAULT NULL,
  `message_count` int NOT NULL DEFAULT 0,
  `source` varchar(30) NOT NULL DEFAULT '管理端',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_chat_session_no`(`session_no` ASC) USING BTREE,
  INDEX `idx_chat_session_app`(`app_id` ASC, `user_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `chunk_strategy`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `strategy_type` varchar(30) NOT NULL,
  `chunk_size` int NOT NULL DEFAULT 500,
  `chunk_overlap` int NOT NULL DEFAULT 50,
  `parent_chunk_size` int NULL DEFAULT NULL,
  `separators` varchar(255) NULL DEFAULT NULL,
  `is_default` varchar(10) NOT NULL DEFAULT '否',
  `remark` varchar(500) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `document_process_task`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `kb_id` int NOT NULL,
  `document_id` int NULL DEFAULT NULL,
  `task_type` varchar(30) NOT NULL,
  `task_status` varchar(30) NOT NULL DEFAULT '等待中',
  `total_count` int NOT NULL DEFAULT 0,
  `success_count` int NOT NULL DEFAULT 0,
  `fail_count` int NOT NULL DEFAULT 0,
  `error_message` varchar(500) NULL DEFAULT NULL,
  `start_time` datetime NULL DEFAULT NULL,
  `end_time` datetime NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_document_process_task_doc`(`document_id` ASC, `task_type` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `eval_case`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `dataset_id` int NOT NULL,
  `question` varchar(1000) NOT NULL,
  `ground_truth` longtext NULL,
  `reference_chunk_ids` varchar(500) NULL DEFAULT NULL,
  `source` varchar(30) NOT NULL DEFAULT '手工录入',
  `enabled` varchar(10) NOT NULL DEFAULT '是',
  `remark` varchar(500) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_eval_case_dataset`(`dataset_id` ASC, `enabled` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `eval_case_result`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_id` int NOT NULL,
  `case_id` int NOT NULL,
  `answer` longtext NULL,
  `retrieved_chunk_ids` varchar(500) NULL DEFAULT NULL,
  `faithfulness` decimal(5, 4) NULL DEFAULT NULL,
  `answer_relevancy` decimal(5, 4) NULL DEFAULT NULL,
  `context_precision` decimal(5, 4) NULL DEFAULT NULL,
  `context_recall` decimal(5, 4) NULL DEFAULT NULL,
  `avg_score` decimal(5, 4) NULL DEFAULT NULL,
  `error_message` varchar(500) NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_eval_case_result_task`(`task_id` ASC, `case_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `eval_dataset`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `kb_id` int NULL DEFAULT NULL,
  `description` varchar(1000) NULL DEFAULT NULL,
  `case_count` int NOT NULL DEFAULT 0,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_eval_dataset_kb`(`kb_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `eval_report`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `report_no` varchar(64) NOT NULL,
  `task_id` int NOT NULL,
  `strategy_name` varchar(255) NULL DEFAULT NULL,
  `strategy_snapshot` text NULL,
  `case_count` int NOT NULL DEFAULT 0,
  `faithfulness_avg` decimal(5, 4) NULL DEFAULT NULL,
  `answer_relevancy_avg` decimal(5, 4) NULL DEFAULT NULL,
  `context_precision_avg` decimal(5, 4) NULL DEFAULT NULL,
  `context_recall_avg` decimal(5, 4) NULL DEFAULT NULL,
  `overall_score` decimal(5, 4) NULL DEFAULT NULL,
  `conclusion` longtext NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_eval_report_no`(`report_no` ASC) USING BTREE,
  INDEX `idx_eval_report_task`(`task_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `eval_task`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `task_no` varchar(64) NOT NULL,
  `dataset_id` int NOT NULL,
  `app_id` int NULL DEFAULT NULL,
  `retrieval_strategy_id` int NULL DEFAULT NULL,
  `strategy_snapshot` text NULL,
  `judge_model_id` int NULL DEFAULT NULL,
  `task_status` varchar(30) NOT NULL DEFAULT '等待中',
  `total_count` int NOT NULL DEFAULT 0,
  `success_count` int NOT NULL DEFAULT 0,
  `fail_count` int NOT NULL DEFAULT 0,
  `error_message` varchar(500) NULL DEFAULT NULL,
  `start_time` datetime NULL DEFAULT NULL,
  `end_time` datetime NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_user_id` int NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_eval_task_no`(`task_no` ASC) USING BTREE,
  INDEX `idx_eval_task_dataset`(`dataset_id` ASC, `task_status` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `function_tool`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `tool_code` varchar(100) NOT NULL,
  `tool_name` varchar(255) NOT NULL,
  `description` varchar(1000) NULL DEFAULT NULL,
  `input_schema` text NULL,
  `enabled` varchar(10) NOT NULL DEFAULT '是',
  `sort` int NULL DEFAULT 0,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_function_tool_code`(`tool_code` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `knowledge_base`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `description` varchar(1000) NULL DEFAULT NULL,
  `embedding_model_id` int NULL DEFAULT NULL,
  `chunk_strategy_id` int NULL DEFAULT NULL,
  `document_count` int NOT NULL DEFAULT 0,
  `chunk_count` int NOT NULL DEFAULT 0,
  `status` varchar(20) NOT NULL DEFAULT '正常',
  `create_user_id` int NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_knowledge_base_user`(`create_user_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `knowledge_chunk`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `kb_id` int NOT NULL,
  `document_id` int NOT NULL,
  `parent_id` int NULL DEFAULT NULL,
  `chunk_index` int NOT NULL DEFAULT 0,
  `chunk_type` varchar(20) NOT NULL DEFAULT '普通块',
  `content` longtext NOT NULL,
  `char_count` int NOT NULL DEFAULT 0,
  `page_no` int NULL DEFAULT NULL,
  `title_path` varchar(500) NULL DEFAULT NULL,
  `extra_meta` text NULL,
  `vector_status` varchar(30) NOT NULL DEFAULT '待向量化',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_knowledge_chunk_doc`(`document_id` ASC, `chunk_index` ASC) USING BTREE,
  INDEX `idx_knowledge_chunk_kb`(`kb_id` ASC, `vector_status` ASC) USING BTREE,
  INDEX `idx_knowledge_chunk_parent`(`parent_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `knowledge_document`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `kb_id` int NOT NULL,
  `name` varchar(255) NOT NULL,
  `file_name` varchar(500) NULL DEFAULT NULL,
  `file_url` varchar(500) NULL DEFAULT NULL,
  `file_type` varchar(30) NULL DEFAULT NULL,
  `file_size` bigint NULL DEFAULT 0,
  `parse_status` varchar(30) NOT NULL DEFAULT '待解析',
  `parse_error` varchar(500) NULL DEFAULT NULL,
  `parsed_text` longtext NULL,
  `has_table` varchar(10) NOT NULL DEFAULT '否',
  `has_ocr` varchar(10) NOT NULL DEFAULT '否',
  `char_count` int NOT NULL DEFAULT 0,
  `chunk_count` int NOT NULL DEFAULT 0,
  `vector_status` varchar(30) NOT NULL DEFAULT '待向量化',
  `upload_user_id` int NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_knowledge_document_kb`(`kb_id` ASC, `parse_status` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `message_feedback`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `message_id` int NOT NULL,
  `user_id` int NULL DEFAULT NULL,
  `feedback_type` varchar(20) NOT NULL,
  `reason` varchar(500) NULL DEFAULT NULL,
  `converted` varchar(10) NOT NULL DEFAULT '否',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_message_feedback_msg`(`message_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `message_reference`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `message_id` int NOT NULL,
  `chunk_id` int NOT NULL,
  `document_id` int NULL DEFAULT NULL,
  `chunk_content` longtext NULL,
  `score` decimal(10, 6) NULL DEFAULT NULL,
  `rank_no` int NULL DEFAULT NULL,
  `retrieval_source` varchar(30) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_message_reference_msg`(`message_id` ASC, `rank_no` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `prompt_template`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `code` varchar(100) NOT NULL,
  `name` varchar(255) NOT NULL,
  `scene` varchar(100) NULL DEFAULT NULL,
  `content` longtext NOT NULL,
  `variables` varchar(500) NULL DEFAULT NULL,
  `enabled` varchar(10) NOT NULL DEFAULT '是',
  `remark` varchar(500) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_prompt_template_code`(`code` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `qa_app`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `app_code` varchar(64) NOT NULL,
  `description` varchar(1000) NULL DEFAULT NULL,
  `avatar` varchar(500) NULL DEFAULT NULL,
  `chat_model_id` int NULL DEFAULT NULL,
  `retrieval_strategy_id` int NULL DEFAULT NULL,
  `prompt_code` varchar(100) NULL DEFAULT NULL,
  `agent_enabled` varchar(10) NOT NULL DEFAULT '否',
  `max_history` int NOT NULL DEFAULT 6,
  `empty_answer` varchar(500) NULL DEFAULT NULL,
  `share_enabled` varchar(10) NOT NULL DEFAULT '否',
  `status` varchar(20) NOT NULL DEFAULT '正常',
  `create_user_id` int NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_qa_app_code`(`app_code` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `qa_app_kb`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `app_id` int NOT NULL,
  `kb_id` int NOT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_qa_app_kb`(`app_id` ASC, `kb_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `retrieval_debug_record`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `kb_id` int NOT NULL,
  `query` varchar(1000) NOT NULL,
  `strategy_ids` varchar(255) NULL DEFAULT NULL,
  `result_snapshot` longtext NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_user_id` int NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_retrieval_debug_kb`(`kb_id` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `retrieval_strategy`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `vector_enabled` varchar(10) NOT NULL DEFAULT '是',
  `vector_top_k` int NOT NULL DEFAULT 5,
  `bm25_enabled` varchar(10) NOT NULL DEFAULT '否',
  `bm25_top_k` int NOT NULL DEFAULT 5,
  `rrf_k` int NOT NULL DEFAULT 60,
  `rerank_enabled` varchar(10) NOT NULL DEFAULT '否',
  `rerank_model_id` int NULL DEFAULT NULL,
  `rerank_top_n` int NOT NULL DEFAULT 3,
  `query_rewrite_enabled` varchar(10) NOT NULL DEFAULT '否',
  `rewrite_type` varchar(30) NULL DEFAULT NULL,
  `multi_query_count` int NOT NULL DEFAULT 3,
  `parent_recall_enabled` varchar(10) NOT NULL DEFAULT '否',
  `vector_score_threshold` decimal(5, 3) NULL DEFAULT NULL,
  `rerank_score_threshold` decimal(5, 3) NULL DEFAULT NULL,
  `metadata_filter` varchar(1000) NULL DEFAULT NULL,
  `is_default` varchar(10) NOT NULL DEFAULT '否',
  `remark` varchar(500) NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `tool_call_log`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `run_id` int NULL DEFAULT NULL,
  `step_id` int NULL DEFAULT NULL,
  `tool_code` varchar(100) NOT NULL,
  `tool_name` varchar(255) NULL DEFAULT NULL,
  `request_params` text NULL,
  `response_result` longtext NULL,
  `call_status` varchar(20) NOT NULL DEFAULT '成功',
  `error_message` varchar(500) NULL DEFAULT NULL,
  `cost_millis` bigint NULL DEFAULT NULL,
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  INDEX `idx_tool_call_log_run`(`run_id` ASC) USING BTREE,
  INDEX `idx_tool_call_log_tool`(`tool_code` ASC, `call_status` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

CREATE TABLE `user`  (
  `id` int NOT NULL AUTO_INCREMENT,
  `username` varchar(100) NOT NULL,
  `password` varchar(255) NOT NULL,
  `name` varchar(100) NOT NULL,
  `avatar` varchar(500) NULL DEFAULT NULL,
  `role` varchar(30) NOT NULL DEFAULT 'USER',
  `phone` varchar(30) NULL DEFAULT NULL,
  `email` varchar(100) NULL DEFAULT NULL,
  `status` varchar(20) NOT NULL DEFAULT 'NORMAL',
  `create_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `update_time` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `uk_user_username`(`username` ASC) USING BTREE
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;
