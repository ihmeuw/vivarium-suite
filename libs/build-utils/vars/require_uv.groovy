/**
 * Return the path to the uv in dir, and fail the build if it does not run.
 *
 * Jenkins does not install uv. uv is installed by hand, once, in each fixed directory
 * that callers pass (UV_BIN_DIR in reusable_pipeline): /svc-simsci/uv-bin on each
 * matrix-tasks node, and /mnt/team/simulation_science/priv/engineering/jenkins/uv-bin
 * for Slurm builds and for cleanup on slurm nodes. The README says how. If uv is
 * missing, the error gives the install command.
 */
def call(String dir) {
    String uv = "${dir}/uv"
    int status = sh(returnStatus: true, script: "'${uv}' --version")
    if (status != 0) {
        error(
            "No working uv at ${uv} on ${env.NODE_NAME}. Install it once on this node with:\n" +
            "  curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL='${dir}' sh"
        )
    }
    return uv
}
