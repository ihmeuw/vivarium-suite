/**
 * Return the path to the Jenkins uv, and fail the build if it does not run.
 *
 * Jenkins does not install uv. uv is installed by hand, once, in dir below. dir is on
 * the shared filesystem, so every build node and the Slurm compute nodes use the same
 * uv. The README says how to install it. If uv is missing, the error gives the
 * install command.
 */
def call() {
    String dir = '/mnt/team/simulation_science/priv/engineering/jenkins/uv-bin'
    String uv = "${dir}/uv"
    int status = sh(returnStatus: true, script: "'${uv}' --version")
    if (status != 0) {
        error(
            "No working uv at ${uv} on ${env.NODE_NAME}. Install it once with:\n" +
            "  curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL='${dir}' sh"
        )
    }
    return uv
}
