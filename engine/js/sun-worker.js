// Module worker for dem.js's sun:// tiles: the ray march and PNG encoding.
import {shadeSun} from "./dem.js";

onmessage = async ({data: {id, job}}) => {
    try {
        const png = await shadeSun(job);
        postMessage({id, png}, [png]);
    } catch (err) {
        postMessage({id, error: String(err)});
    }
};
