select coalesce(s.session_id, f.session_id) as session_id
from {{ ref('stg_web_session') }} as s
full outer join {{ ref('fact_web_session') }} as f using (session_id)
left join {{ ref('dim_customer') }} as c on c.customer_id = s.customer_id
where s.session_id is null or f.session_id is null
   or (s.customer_id is not null and c.customer_key is null)
   or f.customer_key is distinct from
       case when s.customer_id is null then -1 else c.customer_key end
