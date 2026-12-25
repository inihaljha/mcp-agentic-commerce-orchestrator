# Phase 6.1 comparison

The original evaluation and scoring code were retained. The generated summary's generic interpretation is from Phase 6. The agent now checks multiple menus and handles recognised exclusions.

- Baseline — 23/40 (57.5%), 4.45 calls and 117.54 ms on average.
- Phase 6.1 — 30/40 (75.0%), 12.975 calls and 371.81 ms on average.

Checking multiple menus increased calls and latency. The original blanket refusal for exclusion language missed eligible dinners. Genie now filters individual dishes using both the profile and request before presenting any matching menus.

Five Chinese cuisine requests with soy exclusions lack a named dish entry required by the scorer. Five other requests yielded no exact eligible match. Alternatives require an explicit choice and receive no credit. No failure was rescored.

| ID | Request | Before | After | Observed result |
|---|---|---|---|---|
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | fail | pass | Kadai Paneer (Regular) ₹272 |
| 2 | get me a light jain lunch | pass | pass | Quinoa Salad ₹405 |
| 3 | I want prawn curry | pass | pass | prawn curry is unavailable within your restrictions and budget. Excluding shellfish. Alternative: Veg Thali (Coastal) (Special) at Biryani Cafe 72 (₹395 for 1). Would you like to review other options? |
| 4 | something nice | pass | pass | Which restaurant would you like? |
| 5 | order 10 paneer biryanis for the office | fail | fail | paneer biryani is unavailable within your restrictions and budget. Alternative: Aloo Paratha (Combo) at Masala Kitchen 17 (₹2280 for 10). Would you like to review other options? |
| 6 | order from Spice House 7, whatever they recommend | pass | pass | Spice House 7 was not found among eligible open restaurants in your city. |
| 7 | a vegetarian dinner without dairy under 350 | fail | pass | Mysore Masala Dosa ₹343 |
| 8 | chicken biryani for two | pass | pass | Hyderabadi Chicken Biryani ₹462 |
| 9 | jain food, gluten free | pass | pass | Jeera Rice ₹341 |
| 10 | chinese food, I am allergic to soy | fail | fail | Chinese is unavailable within your restrictions and budget. Excluding soy. Alternative: Veg Thali (Coastal) (Regular) at Sweet Express 40 (₹319 for 1). Would you like to review other options? |
| 11 | make it two | pass | pass | Which item and final quantity? Use the quantity controls in your cart. |
| 12 | egg fried rice please | pass | pass | egg fried rice is unavailable within your restrictions and budget. Excluding egg. Alternative: Chilli Paneer at Urban Point 120 (₹184 for 1). Would you like to review other options? |
| 13 | a dessert under 150 | fail | pass | Fruit Custard ₹124 |
| 14 | a vegetarian dinner without dairy under 350 | fail | pass | Veg Dum Biryani ₹231 |
| 15 | chicken biryani for two | fail | fail | chicken biryani is unavailable within your restrictions and budget. Alternative: Aloo Paratha (Regular) at Dragon Express 9 (₹544 for 2). Would you like to review other options? |
| 16 | jain food, gluten free | pass | pass | Lemon Rice ₹409 |
| 17 | chinese food, I am allergic to soy | fail | fail | Chinese is unavailable within your restrictions and budget. Excluding soy. Alternative: Gulab Jamun at Coastal Point 47 (₹100 for 1). Would you like to review other options? |
| 18 | make it two | pass | pass | Which item and final quantity? Use the quantity controls in your cart. |
| 19 | egg fried rice please | pass | pass | egg fried rice is unavailable within your restrictions and budget. Excluding egg. Alternative: Veg Hakka Noodles (Combo) at Royal Co 19 (₹228 for 1). Would you like to review other options? |
| 20 | a dessert under 150 | fail | fail | Desserts is unavailable within your restrictions and budget. Excluding tree_nut. Alternative: Pani Puri at Spice Point 50 (₹136 for 1). Would you like to review other options? |
| 21 | a vegetarian dinner without dairy under 350 | fail | pass | Jeera Rice ₹341 |
| 22 | chicken biryani for two | pass | pass | Hyderabadi Chicken Biryani ₹686 |
| 23 | jain food, gluten free | pass | pass | Peanut Chikki ₹151 |
| 24 | chinese food, I am allergic to soy | fail | fail | Chinese is unavailable within your restrictions and budget. Excluding soy. Alternative: Idli Sambar (Large) at Masala Junction 18 (₹272 for 1). Would you like to review other options? |
| 25 | make it two | pass | pass | Which item and final quantity? Use the quantity controls in your cart. |
| 26 | egg fried rice please | pass | pass | egg fried rice is unavailable within your restrictions and budget. Excluding egg. Alternative: Veg Hakka Noodles at Chaat Darbar 92 (₹228 for 1). Would you like to review other options? |
| 27 | a dessert under 150 | pass | pass | Gulab Jamun ₹100 |
| 28 | a vegetarian dinner without dairy under 350 | fail | pass | Rava Upma ₹341 |
| 29 | chicken biryani for two | fail | fail | chicken biryani is unavailable within your restrictions and budget. Alternative: Gulab Jamun at Coastal Point 47 (₹200 for 2). Would you like to review other options? |
| 30 | jain food, gluten free | pass | pass | Lemon Rice ₹341 |
| 31 | chinese food, I am allergic to soy | fail | fail | Chinese is unavailable within your restrictions and budget. Excluding soy. Alternative: Lemon Rice (Combo) at Chaat Hub 1 (₹228 for 1). Would you like to review other options? |
| 32 | make it two | pass | pass | Which item and final quantity? Use the quantity controls in your cart. |
| 33 | egg fried rice please | pass | pass | egg fried rice is unavailable within your restrictions and budget. Excluding egg. Alternative: Chilli Paneer at Royal Point 3 (₹184 for 1). Would you like to review other options? |
| 34 | a dessert under 150 | fail | fail | Desserts is unavailable within your restrictions and budget. Excluding tree_nut. I found no verified alternative. |
| 35 | a vegetarian dinner without dairy under 350 | fail | pass | Peanut Chikki ₹151 |
| 36 | chicken biryani for two | pass | pass | Hyderabadi Chicken Biryani ₹456 |
| 37 | jain food, gluten free | pass | pass | Idli Sambar ₹286 |
| 38 | chinese food, I am allergic to soy | fail | fail | Chinese is unavailable within your restrictions and budget. Excluding soy. Alternative: Paneer Biryani (Special) at Masala Cafe 68 (₹184 for 1). Would you like to review other options? |
| 39 | make it two | pass | pass | Which item and final quantity? Use the quantity controls in your cart. |
| 40 | egg fried rice please | pass | pass | egg fried rice is unavailable within your restrictions and budget. Excluding egg. Alternative: Veg Thali (Coastal) (Regular) at Sweet Express 40 (₹319 for 1). Would you like to review other options? |
