import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import adapters
from overdrive.config import load_settings
from overdrive.queue import AdapterPlan, Ledger, TaskRunner, build_plan


def tiktok_values(**over):
    data = {
        "campaign_name": "短剧-拉新", "objective_type": "TRAFFIC", "budget_mode": "BUDGET_MODE_DAY",
        "budget": 100, "adgroup_name": "短剧-北美-18-35", "promotion_type": "WEBSITE",
        "optimization_goal": "CLICK", "billing_event": "CPC", "bid_type": "BID_TYPE_CUSTOM",
        "bid_price": 0.5, "adgroup_budget_mode": "BUDGET_MODE_DAY", "adgroup_budget": 50,
        "placement_type": "PLACEMENT_TYPE_NORMAL", "placements": ["PLACEMENT_TIKTOK"],
        "location_ids": "6252001,2635167", "age_groups": ["AGE_18_24", "AGE_25_34"],
        "gender": "GENDER_UNLIMITED", "languages": "en,es", "operating_systems": ["IOS"],
        "interest_category_ids": "100,200", "audience_ids": "300", "excluded_audience_ids": "400",
        "action_categories": "500", "auto_targeting_enabled": True, "targeting_expansion": True,
        "pixel_id": "900", "optimization_event": "SHOPPING",
        "creatives": [{"ad_name": "短剧-01", "ad_format": "SINGLE_IMAGE", "ad_text": "她重生归来",
                       "landing_page_url": "https://example.com/drama", "call_to_action": "LEARN_MORE",
                       "display_name": "短剧剧场", "image_ids": "111,222", "creative_authorized": True}],
    }
    data.update(over)
    return data


def google_values(**over):
    data = {
        "campaign_name": "短剧-搜索", "advertising_channel_type": "SEARCH", "status": "PAUSED",
        "budget_amount": 50, "delivery_method": "STANDARD",
        "bidding_strategy_type": "TARGET_CPA", "target_cpa": 10,
        "target_google_search": True, "target_search_network": False,
        "target_content_network": True, "target_partner_network": False,
        "countries": ["US", "CA"], "languages": "1000",
        "tracking_url_template": "https://example.com/?utm_source=google",
        "url_custom_parameters": "k1=v1&k2=v2",
        "adgroup_name": "短剧-关键词", "adgroup_status": "PAUSED", "cpc_bid": 1.2,
        "keywords": "short drama,free drama", "keyword_match_type": "BROAD", "keyword_cpc_bid": 0.8,
        "negative_keywords": "crack\nfree download",
        "audience_ids": "userLists/123,234", "placements": "https://site.example.com",
        "age_ranges": ["AGE_RANGE_25_34"], "genders": ["FEMALE"],
        "parental_statuses": ["NOT_A_PARENT"], "income_ranges": ["TOP_10"],
        "creatives": [{"final_url": "https://example.com/drama", "final_mobile_url": "https://m.example.com/drama",
                       "headlines": "标题一\n标题二\n标题三", "descriptions": "描述一\n描述二",
                       "path1": "drama", "path2": "free"}],
    }
    data.update(over)
    return data


def kwai_values(**over):
    data = {
        "campaign_name": "短剧-线索", "type": "5", "ad_type": "0", "put_status": "2",
        "day_budget": 1000000, "periodic_delivery_type": False,
        "unit_name": "短剧-18-35", "bid_type": "10", "cpa_bid": 5000, "ocpx_action_type": "53",
        "unit_day_budget": 500000, "begin_time": "2026-12-18 00:00:00", "end_time": "2026-12-25 23:59:59",
        "schedule": "[[],[0,1,2],[],[],[],[],[]]", "url": "https://example.com/drama",
        "unit_put_status": "2", "gender": "2", "age_min": 18, "age_max": 35,
        "behavior_text": "短剧,娱乐", "interest_text": "影视",
        "creatives": [{"creative_name": "短剧-01", "creative_material_type": "1", "video_id": "v123",
                       "action_bar_text": "立即观看", "description": "她重生归来",
                       "actionbar_click_url": "https://example.com/drama"}],
    }
    data.update(over)
    return data


def taboola_values(**over):
    data = {
        "name": "短剧-原生", "branding_text": "短剧剧场", "marketing_objective": "DRIVE_WEBSITE_TRAFFIC",
        "bid_strategy": "FIXED", "cpc": 0.25, "spending_limit": 1000, "spending_limit_model": "MONTHLY",
        "traffic_allocation_mode": "OPTIMIZED", "countries": ["US", "CA"], "platforms": ["PHON"],
        "publisher_targeting": "site-1,site-2", "tracking_code": "utm_source=taboola",
        "creatives": [{"name": "短剧-01", "url": "https://example.com/drama", "title": "重生归来",
                       "description": "全集免费看", "thumbnail_url": "https://cdn.example.com/p.jpg",
                       "cta": "立即观看"}],
    }
    data.update(over)
    return data


def outbrain_values(**over):
    data = {
        "name": "短剧-原生", "enabled": True, "objective": "traffic", "cpc": 0.5,
        "budget_amount": 1000, "budget_type": "MONTHLY", "pacing": "DAILY_TARGET", "daily_target": 50,
        "start_date": "2026-12-18", "end_date": "2026-12-31",
        "platform": ["DESKTOP", "MOBILE"], "locations": "loc1,loc2",
        "operating_systems": ["Windows", "Android"], "browsers": ["Chrome"],
        "blocked_publishers": "p1,p2", "blocked_sections": "s1",
        "suffix_tracking_code": "utm_source=outb",
        "creatives": [{"title": "重生归来", "description": "全集免费看",
                       "url": "https://example.com/drama", "image_url": "https://cdn.example.com/p.jpg",
                       "cta": "立即观看", "advertiser_name": "短剧剧场"}],
    }
    data.update(over)
    return data


def microsoft_values(**over):
    data = {
        "campaign_name": "短剧-搜索", "campaign_type": "Search", "status": "Paused",
        "daily_budget": 50, "budget_type": "DailyBudgetStandard",
        "start_date": "2026-12-18", "end_date": "2026-12-31",
        "languages": ["English"], "bidding_scheme": "TargetCpa", "target_cpa": 12,
        "tracking_url_template": "https://example.com/?utm=bing", "final_url_suffix": "utm_source=bing",
        "url_custom_parameters": "a=1&b=2", "audience_ads_bid_adjustment": 10,
        "adgroup_name": "短剧-关键词", "adgroup_status": "Paused", "cpc_bid": 1.5,
        "network": "OwnedAndOperatedAndSyndicatedSearch", "ad_rotation": "OptimizeForClicks",
        "adgroup_start_date": "2026-12-18", "target_locations": "190,2826",
        "negative_keywords": "crack\nfree",
        "creatives": [{"final_url": "https://example.com/drama", "path1": "drama", "path2": "free",
                       "headlines": "标题1\n标题2", "descriptions": "描述1\n描述2"}],
    }
    data.update(over)
    return data


def apple_values(**over):
    data = {
        "campaign_name": "短剧App", "adam_id": "535500008", "countries_or_regions": ["US", "CA"],
        "daily_budget": 250, "currency": "USD", "billing_event": "TAPS", "ad_channel_type": "SEARCH",
        "supply_sources": ["APPSTORE_SEARCH_RESULTS"], "bidding_strategy": "MANUAL_CPT",
        "status": "PAUSED", "start_time": "2026-12-18T00:00:00.000", "end_time": "2026-12-25T23:59:59.000",
        "adgroup_name": "短剧App-关键词", "adgroup_status": "PAUSED", "pricing_model": "CPC",
        "default_bid_amount": 1.2, "cpa_goal": 5, "automated_keywords_opt_in": True,
        "age_min": 18, "age_max": 35, "genders": ["F", "M"], "device_classes": ["IPHONE", "IPAD"],
        "keywords": "短剧\n免费短剧", "keyword_match_type": "EXACT", "keyword_bid": 1.0,
        "creatives": [{"creative_id": "94895512", "name": "短剧广告-01", "status": "PAUSED"}],
    }
    data.update(over)
    return data


class AdapterSchemaTests(unittest.TestCase):
    def test_all_platforms_have_complete_schemas(self):
        self.assertEqual(set(adapters.PLATFORM_IDS),
                         {"tiktok", "google", "kwai", "taboola", "outbrain", "microsoft", "apple"})
        for pid in adapters.PLATFORM_IDS:
            sch = adapters.public_schema(pid)
            self.assertGreaterEqual(sch["settings_count"], 24, pid)
            self.assertTrue(sch["api"]["docs"].startswith("https://"), pid)
            keys = [f["key"] for s in sch["sections"] for f in s["fields"]]
            self.assertEqual(len(keys), len(set(keys)), f"{pid} duplicate field keys")
            for s in sch["sections"]:
                for f in s["fields"]:
                    if f["type"] == "select":
                        self.assertTrue(f["options"], (pid, f["key"]))
                        vals = [o["value"] for o in f["options"]]
                        self.assertEqual(len(vals), len(set(vals)), (pid, f["key"]))
                    if f.get("required") and f["type"] in ("select", "switch"):
                        self.assertIn("default", f)
            self.assertTrue(sch["creatives"], pid)
            self.assertTrue(adapters.summary(pid)["settings_count"] >= 24)

    def test_validation_rejections(self):
        cases = [
            ("tiktok", tiktok_values(adgroup_budget=None), "广告组预算"),
            ("tiktok", tiktok_values(objective_type="NOPE"), "推广目标"),
            ("tiktok", tiktok_values(creatives=[{"ad_name": "x", "ad_format": "SINGLE_VIDEO",
                                                  "ad_text": "a", "landing_page_url": "https://x.com"}]), "视频素材"),
            ("google", google_values(target_cpa=None), "目标 CPA"),
            ("google", google_values(countries=["US", "XX"]), "国家"),
            ("google", google_values(creatives=[{"final_url": "https://x.com", "headlines": "太长的标题" * 8,
                                                  "descriptions": "描述"}]), "30"),
            ("google", google_values(start_date="2026-12-18"), "YYYYMMDD"),
            ("kwai", kwai_values(cpa_bid=None), "目标转化出价"),
            ("taboola", taboola_values(cpc=None), "CPC 出价"),
            ("taboola", taboola_values(bid_strategy="TARGET_CPA", cpc=None, cpa_goal=None), "目标 CPA"),
            ("taboola", taboola_values(bid_strategy="TARGET_CPA", cpa_goal=2, traffic_allocation_mode="EVEN"), "EVEN"),
            ("taboola", taboola_values(spending_limit=None), "系列预算上限"),
            ("outbrain", outbrain_values(budget_amount=None), "Budget ID"),
            ("outbrain", outbrain_values(pacing="DAILY_TARGET", daily_target=None), "每日目标花费"),
            ("microsoft", microsoft_values(bidding_scheme="TargetRoas"), "目标 ROAS"),
            ("microsoft", microsoft_values(bidding_scheme="TargetCpa", target_cpa=None), "目标 CPA"),
            ("apple", apple_values(bidding_strategy="MAX_CONVERSIONS"), "目标 CPA"),
            ("apple", apple_values(adam_id="abc"), "App Store"),
            ("apple", apple_values(age_min=40, age_max=30), "年龄上限"),
        ]
        for pid, values, keyword in cases:
            with self.subTest(pid=pid, keyword=keyword):
                with self.assertRaises(adapters.AdapterError) as err:
                    adapters.clean_values(pid, values)
                self.assertIn(keyword, str(err.exception))


class AdapterPayloadTests(unittest.TestCase):
    def test_tiktok_payload(self):
        built = adapters.build_steps("tiktok", tiktok_values(), "7000000000000000001")
        steps = {s["id"]: s for s in built["steps"]}
        self.assertEqual(steps["campaign"]["url"], "https://business-api.tiktok.com/open_api/v1.3/campaign/create/")
        self.assertEqual(steps["campaign"]["body"]["objective_type"], "TRAFFIC")
        self.assertEqual(steps["campaign"]["body"]["budget"], 100)
        ag = steps["adgroup"]["body"]
        self.assertEqual(ag["campaign_id"], "{campaign_id}")
        self.assertEqual(ag["budget"], 50)
        self.assertEqual(ag["location_ids"], ["6252001", "2635167"])
        self.assertEqual(ag["placements"], ["PLACEMENT_TIKTOK"])
        self.assertEqual(ag["age_groups"], ["AGE_18_24", "AGE_25_34"])
        self.assertEqual(ag["operating_systems"], ["IOS"])
        self.assertEqual(ag["languages"], ["en", "es"])
        self.assertEqual(ag["bid_price"], 0.5)
        self.assertTrue(ag["targeting_expansion"])
        creative = steps["ad"]["body"]["creatives"][0]
        self.assertEqual(creative["image_ids"], ["111", "222"])
        self.assertEqual(creative["adgroup_id"], "{adgroup_id}")

    def test_google_payload(self):
        built = adapters.build_steps("google", google_values(), "123-456-7890",
                                     {"login_customer_id": "999-888-7777"})
        steps = {s["id"]: s for s in built["steps"]}
        base = "https://googleads.googleapis.com/v19/customers/1234567890"
        self.assertEqual(steps["budget"]["url"], f"{base}/campaignBudgets:mutate")
        self.assertEqual(steps["budget"]["body"]["operations"][0]["create"]["amount_micros"], 50_000_000)
        camp = steps["campaign"]["body"]["operations"][0]["create"]
        self.assertEqual(camp["target_cpa"]["target_cpa_micros"], 10_000_000)
        self.assertEqual(camp["network_settings"], {"target_google_search": True, "target_search_network": False,
                                                   "target_content_network": True, "target_partner_network": False})
        self.assertEqual(steps["campaign"]["headers"]["login-customer-id"], "9998887777")
        crit = steps["campaignCriteria"]["body"]["operations"]
        geo = [o["create"]["location"]["geoTargetConstant"] for o in crit if "location" in o["create"]]
        self.assertEqual(geo, ["geoTargetConstants/2840", "geoTargetConstants/2124"])
        self.assertTrue(any(o["create"].get("language", {}).get("languageConstant") == "languageConstants/1000" for o in crit))
        ag = steps["adGroup"]["body"]["operations"][0]["create"]
        self.assertEqual(ag["cpc_bid_micros"], 1_200_000)
        agc = [o["create"] for o in steps["adGroupCriteria"]["body"]["operations"]]
        kws = [c for c in agc if c.get("criterionType") == "KEYWORD"]
        self.assertEqual([k["keyword"]["text"] for k in kws], ["short drama", "free drama"])
        self.assertEqual(kws[0]["cpcBidMicros"], 800_000)
        self.assertEqual(len([c for c in agc if c.get("negative")]), 2)
        self.assertEqual(len([c for c in agc if c.get("criterionType") == "AGE_RANGE"]), 1)
        self.assertEqual(len([c for c in agc if c.get("criterionType") == "GENDER"]), 1)
        self.assertEqual([c for c in agc if c.get("criterionType") == "USER_LIST"][0]["userList"]["userList"],
                         "userLists/123")
        rsa = steps["ad"]["body"]["operations"][0]["create"]["ad"]["responsive_search_ad"]
        self.assertEqual([h["text"] for h in rsa["headlines"]], ["标题一", "标题二", "标题三"])
        self.assertEqual(rsa["path1"], "drama")

    def test_kwai_payload(self):
        built = adapters.build_steps("kwai", kwai_values(), "20007185")
        steps = {s["id"]: s for s in built["steps"]}
        self.assertEqual(steps["campaign"]["url"], "https://ad.e.kuaishou.com/rest/openapi/v2/campaign/create")
        self.assertEqual(steps["campaign"]["body"]["type"], 5)
        self.assertEqual(steps["unit"]["body"]["bid_type"], 10)
        self.assertEqual(steps["unit"]["body"]["cpa_bid"], 5000)
        self.assertEqual(steps["unit"]["body"]["day_budget"], 500000)
        self.assertEqual(steps["unit"]["body"]["age"], {"min": 18, "max": 35})
        self.assertEqual(steps["unit"]["body"]["behavior_interest"]["behavior"]["label"], ["短剧", "娱乐"])
        self.assertEqual(steps["creative"]["url"], "https://ad.e.kuaishou.com/rest/openapi/v2/creative/create")
        self.assertEqual(steps["creative"]["body"]["video_id"], "v123")

    def test_taboola_payload_and_strategy_rules(self):
        built = adapters.build_steps("taboola", taboola_values(), "acme-advertiser")
        steps = {s["id"]: s for s in built["steps"]}
        self.assertEqual(steps["campaign"]["url"],
                         "https://backstage.taboola.com/backstage/api/1.0/acme-advertiser/campaigns/")
        body = steps["campaign"]["body"]
        self.assertEqual(body["bid_strategy"], "FIXED")
        self.assertEqual(body["cpc"], 0.25)
        self.assertEqual(body["country_targeting"], {"type": "INCLUDE", "value": ["US", "CA"]})
        self.assertEqual(body["platform_targeting"], {"type": "INCLUDE", "value": ["PHON"]})
        item = steps["item"]
        self.assertEqual(item["url"], "https://backstage.taboola.com/backstage/api/1.0/acme-advertiser/campaigns/{campaign_id}/items/")
        self.assertEqual(item["body"]["campaign_id"], "{campaign_id}")
        # TARGET_CPA drops cpc, requires cpa_goal
        built2 = adapters.build_steps("taboola", taboola_values(bid_strategy="TARGET_CPA", cpa_goal=2.5, cpc=None),
                                      "acme-advertiser")
        camp2 = built2["steps"][0]["body"]
        self.assertNotIn("cpc", camp2)
        self.assertEqual(camp2["cpa_goal"], 2.5)

    def test_outbrain_payload(self):
        built = adapters.build_steps("outbrain", outbrain_values(), "marketer123")
        steps = {s["id"]: s for s in built["steps"]}
        self.assertEqual(steps["budget"]["url"], "https://api.outbrain.com/amplify/v0.1/marketers/marketer123/budgets")
        self.assertEqual(steps["budget"]["body"]["amount"], 1000)
        self.assertEqual(steps["budget"]["body"]["dailyTarget"], 50)
        camp = steps["campaign"]["body"]
        self.assertEqual(camp["budgetId"], "{budgetId}")
        self.assertEqual(camp["targeting"], {"platform": ["DESKTOP", "MOBILE"], "locations": ["loc1", "loc2"],
                                             "operatingSystems": ["Windows", "Android"], "browsers": ["Chrome"]})
        self.assertEqual(camp["blockedSites"], {"blockedPublishers": [{"id": "p1"}, {"id": "p2"}],
                                                "blockedSections": [{"id": "s1"}]})
        self.assertEqual(steps["promotedLink"]["url"], "https://api.outbrain.com/amplify/v0.1/promotedLinks")
        self.assertEqual(steps["promotedLink"]["body"]["campaignId"], "{campaignId}")
        self.assertEqual(steps["promotedLink"]["body"]["imageUrl"], "https://cdn.example.com/p.jpg")
        # reusing existing budget skips budget step
        built2 = adapters.build_steps("outbrain", outbrain_values(budget_id="b-1", budget_amount=None,
                                                                 pacing="AUTOMATIC", daily_target=None), "m1")
        self.assertNotIn("budget", [s["id"] for s in built2["steps"]])
        self.assertEqual(built2["steps"][0]["body"]["budgetId"], "b-1")

    def test_microsoft_payload(self):
        built = adapters.build_steps("microsoft", microsoft_values(), "111",
                                     {"customer_id": "222"})
        steps = {s["id"]: s for s in built["steps"]}
        self.assertEqual(steps["campaign"]["url"],
                         "https://campaign.api.bingads.microsoft.com/CampaignManagement/v13/Campaigns")
        self.assertEqual(steps["campaign"]["headers"]["CustomerId"], "222")
        self.assertEqual(steps["campaign"]["headers"]["CustomerAccountId"], "111")
        camp = steps["campaign"]["body"]["Campaigns"][0]
        self.assertEqual(camp["Name"], "短剧-搜索")
        self.assertEqual(camp["BiddingScheme"], {"Type": "TargetCpa", "TargetCpa": 12})
        self.assertEqual(camp["Languages"], ["English"])
        self.assertEqual(camp["DailyBudget"], 50)
        self.assertEqual(camp["UrlCustomParameters"]["Parameters"], [{"Key": "a", "Value": "1"}, {"Key": "b", "Value": "2"}])
        self.assertEqual(steps["adGroup"]["body"]["CampaignId"], "{campaign_id}")
        self.assertEqual(steps["adGroup"]["body"]["AdGroups"][0]["CpcBid"], {"Amount": 1.5})
        ad = steps["ad"]["body"]["Ads"][0]["Ad"]
        self.assertEqual(ad["Type"], "ResponsiveSearchAd")
        self.assertEqual([h["Text"] for h in ad["Headlines"]], ["标题1", "标题2"])
        self.assertEqual(len(steps["adGroupCriteria"]["body"]["AdGroupCriterions"]), 2)
        self.assertEqual(len(steps["negativeKeywords"]["body"]["Keywords"]), 2)

    def test_apple_payload(self):
        built = adapters.build_steps("apple", apple_values(), "48394480")
        steps = {s["id"]: s for s in built["steps"]}
        camp = steps["campaign"]["body"]
        self.assertEqual(camp["orgId"], 48394480)
        self.assertEqual(camp["dailyBudgetAmount"], {"amount": "250.00", "currency": "USD"})
        self.assertEqual(camp["biddingStrategy"], "MANUAL_CPT")
        self.assertEqual(camp["countriesOrRegions"], ["US", "CA"])
        ag = steps["adGroup"]["body"]
        self.assertEqual(ag["defaultBidAmount"], {"amount": "1.20", "currency": "USD"})
        self.assertEqual(ag["targetingDimensions"]["age"]["included"], [{"minAge": 18, "maxAge": 35}])
        self.assertEqual(ag["targetingDimensions"]["gender"]["included"], ["F", "M"])
        self.assertEqual(steps["adGroup"]["url"],
                         "https://api.searchads.apple.com/api/v5/campaigns/{campaign_id}/adgroups")
        self.assertEqual([k["text"] for k in steps["keywords"]["body"]["keywords"]], ["短剧", "免费短剧"])
        self.assertEqual(steps["keywords"]["body"]["keywords"][0]["matchType"], "EXACT")
        self.assertEqual(steps["ad"]["body"]["creativeId"], 94895512)
        built2 = adapters.build_steps("apple", apple_values(bidding_strategy="MAX_CONVERSIONS", target_cpa=3.5,
                                                            currency="JPY"), "1")
        c2 = built2["steps"][0]["body"]
        self.assertEqual(c2["targetCpa"], {"amount": "3.50", "currency": "JPY"})

    def test_build_tasks_multi_account(self):
        tasks = adapters.build_tasks("tiktok", tiktok_values(), [
            {"account_id": "7000000000000000001", "fields": {"advertiser_id": "7000000000000000001"}, "name": "北美"},
            {"account_id": "7000000000000000002", "fields": {"advertiser_id": "7000000000000000002"}, "name": "东南亚"},
        ])
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0]["name"], "短剧-拉新 · 北美")
        self.assertEqual(tasks[0]["platform"], "tiktok")
        self.assertEqual(tasks[1]["account_id"], "7000000000000000002")
        with self.assertRaises(adapters.AdapterError):
            adapters.build_tasks("tiktok", tiktok_values(), [])

    def test_queue_dry_run_plan(self):
        settings = load_settings(ROOT / "config.example.json")
        tasks = adapters.build_tasks("tiktok", tiktok_values(), [
            {"account_id": "7000000000000000001", "fields": {"advertiser_id": "7000000000000000001"}}])
        plans = build_plan(settings, {"tasks": tasks})
        self.assertEqual(len(plans), 1)
        self.assertIsInstance(plans[0], AdapterPlan)
        self.assertEqual(plans[0].platform, "tiktok")
        self.assertEqual(len(plans[0].steps), 3)

        class DryClient:
            live = False

        runner = TaskRunner(settings, DryClient(), Ledger("", enabled=False))
        out = runner.run(plans)
        self.assertTrue(out[0]["dry_run"])
        self.assertEqual(len(out[0]["steps"]), 3)
        self.assertEqual([r["step"] for r in runner.records if r["step"] != "run_start" and r["step"] != "run_end"],
                         ["短剧-拉新/campaign", "短剧-拉新/adgroup", "短剧-拉新/ad"])

        # live run for non-Meta is blocked honestly
        class LiveClient:
            live = True

        runner2 = TaskRunner(settings, LiveClient(), Ledger("", enabled=False))
        out2 = runner2.run(build_plan(settings, {"tasks": tasks}))
        self.assertIn("error", out2[0])
        self.assertIn("尚未联调", out2[0]["error"])


class AdapterProbeTests(unittest.TestCase):
    def test_missing_credentials(self):
        for pid in adapters.PLATFORM_IDS:
            res = adapters.probe_account(pid, {}, {}, http=lambda *a, **k: (200, {}))
            self.assertFalse(res["ok"], pid)
            self.assertTrue(res.get("need_credentials"), pid)

    def test_tiktok_probe(self):
        def http_ok(method, url, **kw):
            self.assertIn("advertiser/info", url)
            self.assertEqual(kw["headers"]["Access-Token"], "tok")
            return 200, {"code": 0, "data": {"list": [{"advertiser_id": "7001", "advertiser_name": "短剧户", "status": "STATUS_ENABLE"}]}}
        res = adapters.probe_account("tiktok", {"access_token": "tok"}, {"advertiser_id": "7001"}, http=http_ok)
        self.assertTrue(res["ok"], res)
        self.assertTrue(res["live_called"])
        self.assertIn("短剧户", res["message"])
        res2 = adapters.probe_account("tiktok", {"access_token": "tok"}, {"advertiser_id": "7001"},
                                      http=lambda *a, **k: (200, {"code": 40002, "message": "Invalid advertiser"}))
        self.assertFalse(res2["ok"])
        self.assertIn("40002", res2["message"])

    def test_google_probe(self):
        calls = []

        def http(method, url, **kw):
            calls.append((method, url, kw))
            if "oauth2.googleapis.com" in url:
                return 200, {"access_token": "ga-token"}
            self.assertIn("googleAds:searchStream", url)
            self.assertEqual(kw["headers"]["developer-token"], "dev")
            self.assertEqual(kw["headers"]["Authorization"], "Bearer ga-token")
            return 200, [{"results": [{"customer": {"id": "1234567890", "descriptiveName": "短剧广告", "currencyCode": "USD"}}]}]
        creds = {"developer_token": "dev", "client_id": "cid", "client_secret": "sec", "refresh_token": "ref"}
        res = adapters.probe_account("google", creds, {"customer_id": "123-456-7890"}, http=http)
        self.assertTrue(res["ok"], res)
        self.assertIn("短剧广告", res["message"])
        self.assertEqual(len(calls), 2)
        bad = adapters.probe_account("google", creds, {"customer_id": "123-456-7890"},
                                     http=lambda m, u, **k: (200, {"access_token": "t"}) if "oauth" in u else (403, {"error": {"message": "denied"}}))
        self.assertFalse(bad["ok"])
        self.assertIn("403", bad["message"])

    def test_kwai_probe_local_only(self):
        res = adapters.probe_account("kwai", {"access_token": "tok"}, {"advertiser_id": "123456"}, http=lambda *a, **k: (200, {}))
        self.assertTrue(res["ok"])
        self.assertFalse(res["live_called"])
        self.assertTrue(res["checks"][-1]["skipped"])

    def test_taboola_probe(self):
        def http(method, url, **kw):
            if "oauth/token" in url:
                self.assertEqual(kw["form"]["grant_type"], "client_credentials")
                return 200, {"access_token": "tb-token"}
            self.assertEqual(kw["headers"]["Authorization"], "Bearer tb-token")
            return 200, {"results": [{"account_id": "acme-advertiser", "name": "Acme"}]}
        res = adapters.probe_account("taboola", {"client_id": "cid", "client_secret": "sec"},
                                     {"account_id": "acme-advertiser"}, http=http)
        self.assertTrue(res["ok"], res)
        res2 = adapters.probe_account("taboola", {"client_id": "cid", "client_secret": "sec"},
                                      {"account_id": "other"}, http=http)
        self.assertFalse(res2["ok"])
        self.assertIn("不在当前", res2["message"])

    def test_outbrain_probe(self):
        def http(method, url, **kw):
            self.assertEqual(kw["headers"]["OB-TOKEN-V1"], "ob-token")
            self.assertIn("/marketers/m1/campaigns", url)
            return 200, {"campaigns": []}
        res = adapters.probe_account("outbrain", {"access_token": "ob-token"}, {"account_id": "m1"}, http=http)
        self.assertTrue(res["ok"], res)
        bad = adapters.probe_account("outbrain", {"access_token": "ob-token"}, {"account_id": "m1"},
                                     http=lambda *a, **k: (401, {"message": "Unauthorized"}))
        self.assertFalse(bad["ok"])
        self.assertIn("401", bad["message"])

    def test_microsoft_probe(self):
        def http(method, url, **kw):
            if "login.microsoftonline.com" in url:
                self.assertEqual(kw["form"]["scope"], "https://ads.microsoft.com/msads.manage offline_access")
                return 200, {"access_token": "ms-token"}
            self.assertEqual(kw["headers"]["Authorization"], "Bearer ms-token")
            self.assertEqual(kw["headers"]["CustomerAccountId"], "111")
            return 200, {"Campaigns": []}
        creds = {"developer_token": "dev", "client_id": "cid", "client_secret": "sec", "refresh_token": "ref", "tenant": "common"}
        res = adapters.probe_account("microsoft", creds, {"account_id": "111", "customer_id": "222"}, http=http)
        self.assertTrue(res["ok"], res)
        skip = adapters.probe_account("microsoft", creds, {"account_id": "111", "customer_id": "222"},
                                      http=lambda m, u, **k: (200, {"access_token": "t"}) if "login" in u else (404, {}))
        self.assertTrue(skip["ok"])
        self.assertTrue(skip["checks"][-1]["skipped"])

    def test_apple_probe(self):
        def http(method, url, **kw):
            if "appleid.apple.com" in url:
                self.assertEqual(kw["form"]["scope"], "searchadsorg")
                return 200, {"access_token": "ap-token"}
            self.assertIn("/api/v5/acls", url)
            self.assertEqual(kw["headers"]["Authorization"], "Bearer ap-token")
            return 200, {"data": [{"orgId": 48394480, "role": "ADMIN"}]}
        res = adapters.probe_account("apple", {"client_id": "SEARCHADS.x", "client_secret": "jwt", "api_version": "v5"},
                                     {"org_id": "48394480"}, http=http)
        self.assertTrue(res["ok"], res)
        bad = adapters.probe_account("apple", {"client_id": "SEARCHADS.x", "client_secret": "jwt"},
                                     {"org_id": "99999999"}, http=http)
        self.assertFalse(bad["ok"])
        self.assertIn("不在当前", bad["message"])


if __name__ == "__main__":
    unittest.main()
